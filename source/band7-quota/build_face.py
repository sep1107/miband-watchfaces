#!/usr/bin/env python3
"""Pack the approved 490×192 landscape face into the Band 7's 192×490 pixels.

The physical panel is portrait. Widget text cannot rotate, so every glyph is
drawn upright in the landscape design and then turned 90° counter-clockwise.
Turning the band 90° clockwise makes that picture read normally.
"""

import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets" / "smart-band-7"
QUOTA = ROOT / "assets" / "quota.json"
WIDTH = 490
HEIGHT = 192
BATTERY_ICON = {"x": 60, "y": 12, "w": 24, "h": 12, "cap_w": 2, "cap_h": 6}
BATTERY_FILL = {
    "x": 62,
    "y": 14,
    "w": 20,
    "h": 8,
    "ok_color": (61, 220, 151, 255),
    "low_color": (232, 90, 90, 255),
    "low_threshold": 20,
}
BATTERY_TEXT = {"x": 91, "cy": 18}
CLOCK_CENTER = (86, 52)
DATE_CENTER = (84, 96)
DEEPSEEK_CENTER = (84, 123)
BALANCE_CENTER = (84, 156)
CARD_W = 153
CARD_H = 90
CARDS = [
    {"key": "claude", "title": "Claude Code", "color": (232, 132, 60, 255), "origin": (166, 4)},
    {"key": "codex_s", "title": "Codex S", "color": (61, 220, 151, 255), "origin": (323, 4)},
    {"key": "codex_c", "title": "Codex C", "color": (47, 191, 138, 255), "origin": (166, 98)},
    {"key": "ag_gemini", "title": "AG Gemini", "color": (108, 140, 255, 255), "origin": (323, 98)},
]
ROWS = ("five_hour", "seven_day")
WEEKDAYS = "一二三四五六日"
SAMPLE = {
    "battery": 82,
    "deepseek": "86.20",
    "claude": (64, 78),
    "codex_s": (38, 59),
    "codex_c": (82, 45),
    "ag_gemini": (75, 90),
}


def font(size, bold=False):
    path = "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf"
    return ImageFont.truetype(path, size)


def cjk(size, bold=False):
    return ImageFont.truetype("/System/Library/Fonts/Hiragino Sans GB.ttc", size, index=2 if bold else 0)


def line_metrics(face):
    ascent, descent = face.getmetrics()
    return ascent, descent, ascent + descent


def glyph(face, char, fill):
    ascent, _, height = line_metrics(face)
    bbox = face.getbbox(char)
    left = min(0, bbox[0])
    right = max(int(round(face.getlength(char))), bbox[2])
    width = max(1, right - left)
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    ImageDraw.Draw(image).text((-left, ascent), char, font=face, fill=fill, anchor="ls")
    return image


def cell(face, char, fill, width):
    piece = glyph(face, char, fill)
    _, _, height = line_metrics(face)
    image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    image.alpha_composite(piece, ((width - piece.width) // 2, 0))
    return image


def device_box(lx, ly, lw, lh):
    # 90° clockwise from the landscape layout, 180° from the previous install.
    return {"x": int(HEIGHT - (ly + lh)), "y": int(lx), "w": int(lh), "h": int(lw)}


def place(upright, lx, ly):
    turned = upright.rotate(270, expand=True)
    rect = device_box(lx, ly, upright.width, upright.height)
    if turned.size != (rect["w"], rect["h"]):
        raise RuntimeError(f"rotated size {turned.size} != {rect['w']}×{rect['h']}")
    return turned, rect


def save(image, name):
    path = ASSETS / name
    image.save(path)
    return name


def draw_chrome():
    image = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 255))
    draw = ImageDraw.Draw(image)
    title_font = font(18, True)
    label_font = font(15, True)
    draw.line([(160, 14), (160, 178)], fill=(40, 40, 40, 255), width=1)
    for spec in CARDS:
        x, y = spec["origin"]
        draw.rounded_rectangle((x, y, x + CARD_W, y + CARD_H), radius=10, fill=(0, 0, 0, 255), outline=(40, 40, 40, 255))
        draw.text((x + 8, y + 16), spec["title"], font=title_font, fill=spec["color"], anchor="lm")
        for index, label in enumerate(("5H", "7D")):
            row = y + 43 + index * 28
            draw.text((x + 8, row), label, font=label_font, fill=(145, 145, 145, 255), anchor="lm")
            track = (x + 31, row - 4, x + 73, row + 4)
            draw.rounded_rectangle(track, radius=4, fill=(30, 30, 30, 255))
    bx, by, bw, bh = BATTERY_ICON["x"], BATTERY_ICON["y"], BATTERY_ICON["w"], BATTERY_ICON["h"]
    cap_w, cap_h = BATTERY_ICON["cap_w"], BATTERY_ICON["cap_h"]
    cap_y = by + (bh - cap_h) // 2
    draw.rounded_rectangle(
        (bx, by, bx + bw - 1, by + bh - 1),
        radius=3,
        fill=(0, 0, 0, 255),
        outline=(145, 145, 145, 255),
        width=1,
    )
    draw.rectangle(
        (bx + bw, cap_y, bx + bw + cap_w - 1, cap_y + cap_h - 1),
        fill=(145, 145, 145, 255),
    )
    draw.text(DEEPSEEK_CENTER, "DeepSeek", font=title_font, fill=(77, 150, 255, 255), anchor="mm")
    return image


def tracks():
    result = []
    for spec in CARDS:
        x, y = spec["origin"]
        for index, row_name in enumerate(ROWS):
            result.append({
                "key": spec["key"],
                "row": row_name,
                "x": x + 31,
                "y": y + 43 + index * 28 - 4,
                "w": 42,
                "h": 8,
                "color": spec["color"],
            })
    return result


def percent_box(face):
    ascent, _, height = line_metrics(face)
    width = int(round(face.getlength("100%"))) + 2
    return ascent, height, width


def render_percents(face, fill):
    ascent, height, width = percent_box(face)
    images = {}
    labels = {None: "--"}
    for value in range(101):
        labels[value] = f"{value}%"
    for value, label in labels.items():
        image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        ImageDraw.Draw(image).text((width - 1, height / 2), label, font=face, fill=fill, anchor="rm")
        name = "pna.png" if value is None else f"p{value:03d}.png"
        images[value] = (image, name)
    return images, width, height


def group_origin(pieces, center):
    total = sum(piece.width for piece in pieces)
    height = pieces[0].height
    left = int(round(center[0] - total / 2))
    top = int(round(center[1] - height / 2))
    return left, top


def icon():
    image = Image.new("RGBA", (120, 120), (0, 0, 0, 255))
    draw = ImageDraw.Draw(image)
    colors = [spec["color"] for spec in CARDS]
    origins = [(16, 16), (64, 16), (16, 64), (64, 64)]
    for origin, color in zip(origins, colors):
        x, y = origin
        draw.rounded_rectangle((x, y, x + 40, y + 40), radius=8, fill=color)
    return image


def js_color(color):
    red, green, blue, _alpha = color
    return f"0x{red:02X}{green:02X}{blue:02X}"


def js(battery_meta, clock, date, balance_meta, percent_rects, bar_tracks):
    battery_json = json.dumps(battery_meta, ensure_ascii=False)
    clock_json = json.dumps(clock, ensure_ascii=False)
    date_json = json.dumps(date, ensure_ascii=False)
    balance_json = json.dumps(balance_meta, ensure_ascii=False)
    percent_json = json.dumps(percent_rects, ensure_ascii=False)
    bars = []
    for track in bar_tracks:
        bars.append(
            "{key:'%s',row:'%s',x:%d,y:%d,w:%d,h:%d,color:%s}"
            % (track["key"], track["row"], track["x"], track["y"], track["w"], track["h"], js_color(track["color"]))
        )
    return """// Generated by build_face.py.
// Physical panel: 192×490. The approved 490×192 picture is rotated 90° CW into it.
// Turn the band 90° counter-clockwise to read the landscape face.
// Edit build_face.py and run it again; this file is rebuilt.

var SCREEN_W = 490
var BATTERY = %s
var CLOCK = %s
var DATE = %s
var BALANCE = %s
var PERCENTS = %s
var BARS = [%s]
var WEEK_SRC = ['wa.png', 'wb.png', 'wc.png', 'wd.png', 'we.png', 'wf.png', 'wg.png']
var SAMPLE = {
  sample: true,
  deepseek: '86.20',
  claude: { five_hour: 64, seven_day: 78 },
  codex_s: { five_hour: 38, seven_day: 59 },
  codex_c: { five_hour: 82, seven_day: 45 },
  ag_gemini: { five_hour: 75, seven_day: 90 },
  updated: ''
}

function pad(value) {
  return value < 10 ? '0' + value : '' + value
}

function decode(buffer, length) {
  var bytes = new Uint8Array(buffer)
  var count = length
  var text = ''
  var index = 0
  var b = 0
  if (typeof count !== 'number' || count < 2 || count > bytes.length) {
    count = 0
    while (count < bytes.length && bytes[count] !== 0) count++
  }
  while (index < count) {
    b = bytes[index++]
    if (b < 0x80) {
      text += String.fromCharCode(b)
    } else if ((b & 0xe0) === 0xc0 && index < count) {
      text += String.fromCharCode(((b & 0x1f) << 6) | (bytes[index++] & 0x3f))
    } else if ((b & 0xf0) === 0xe0 && index + 1 < count) {
      text += String.fromCharCode(((b & 0x0f) << 12) | ((bytes[index++] & 0x3f) << 6) | (bytes[index++] & 0x3f))
    }
  }
  return text
}

function loadQuota() {
  try {
    var handle = hmFS.open_asset('quota.json', hmFS.O_RDONLY)
    var buffer = new ArrayBuffer(768)
    var length = hmFS.read(handle, buffer, 0, 768)
    hmFS.close(handle)
    var data = JSON.parse(decode(buffer, length))
    if (!data || typeof data !== 'object') return SAMPLE
    return data
  } catch (error) {
    return SAMPLE
  }
}

function percent(value) {
  if (typeof value !== 'number' || isNaN(value)) return null
  if (value < 0) return 0
  if (value > 100) return 100
  return Math.round(value)
}

function balanceText(value) {
  if (value === null || value === undefined || value === '' || value === '--') return '--'
  var text = ('' + value).replace(/^\s+|\s+$/g, '')
  var prefix = '¥'
  while (text.length > 0 && (text.charAt(0) === '¥' || text.charAt(0) === '￥' || text.charAt(0) === '$')) {
    if (text.charAt(0) === '$') prefix = '$'
    text = text.slice(1)
  }
  if (!text || text === '--') return '--'
  return prefix + text
}

function weekIndex(sensor) {
  var value = sensor.week
  var index = 0
  if (typeof value !== 'number') return 0
  index = (value + 6) %% 7
  if (index < 0) index += 7
  return index
}

function showImage(widget, rect, src) {
  widget.setProperty(hmUI.prop.MORE, { x: rect.x, y: rect.y, w: rect.w, h: rect.h, src: src })
  widget.setProperty(hmUI.prop.VISIBLE, true)
}

function hideImage(widget) {
  widget.setProperty(hmUI.prop.MORE, { x: 0, y: -40, w: 1, h: 1 })
  widget.setProperty(hmUI.prop.VISIBLE, false)
}

function percentSrc(used) {
  var text = '' + used
  while (text.length < 3) text = '0' + text
  return 'p' + text + '.png'
}

function showLevels() {
  if (typeof hmUI === 'undefined' || !hmUI.show_level) return 3
  var normal = hmUI.show_level.ONLY_NORMAL || 1
  var aod = hmUI.show_level.ONAL_AOD || hmUI.show_level.ONLY_AOD || 2
  return normal | aod
}

function makeImage(rect, src, level) {
  return hmUI.createWidget(hmUI.widget.IMG, { x: rect.x, y: rect.y, w: rect.w, h: rect.h, src: src, show_level: level })
}

function paint(widgets, sensor, batSensor, quota) {
  var clock = pad(sensor.hour) + ':' + pad(sensor.minute)
  var month = pad(sensor.month)
  var day = pad(sensor.day)
  var dateChars = [month.charAt(0), month.charAt(1), '月', day.charAt(0), day.charAt(1), '日', '周', WEEK_SRC[weekIndex(sensor)]]
  var balance = balanceText(quota.deepseek)
  var index = 0
  var cursor = 0
  var total = 0
  var left = 0
  var widths = []
  var width = 0
  var used = null
  var filled = 0
  var field = null
  var block = null
  var bat = null
  var batText = '--'
  var batLow = false
  var batSources = BATTERY.sources
  var batBar = BATTERY.bar
  var batFilled = 0
  var activeBar = null
  var inactiveBar = null

  try {
    if (batSensor && typeof batSensor.current === 'number' && !isNaN(batSensor.current)) {
      bat = percent(batSensor.current)
    }
  } catch (error) {}
  if (bat !== null) {
    batText = '' + bat + '%%'
    batLow = bat <= batBar.lowThreshold
    if (batLow) batSources = BATTERY.lowSources
  }
  left = BATTERY.left
  for (index = 0; index < widgets.bat.length; index++) {
    if (index >= batText.length || !BATTERY.widths[batText.charAt(index)]) {
      hideImage(widgets.bat[index])
      continue
    }
    width = BATTERY.widths[batText.charAt(index)]
    showImage(widgets.bat[index], {
      x: 192 - (BATTERY.top + BATTERY.height),
      y: left,
      w: BATTERY.height,
      h: width
    }, batSources[batText.charAt(index)])
    left += width
  }
  if (bat === null || bat === 0) {
    widgets.batBarOk.setProperty(hmUI.prop.VISIBLE, false)
    widgets.batBarLow.setProperty(hmUI.prop.VISIBLE, false)
  } else {
    batFilled = Math.round(batBar.w * bat / 100)
    if (batFilled < 1) batFilled = 1
    activeBar = batLow ? widgets.batBarLow : widgets.batBarOk
    inactiveBar = batLow ? widgets.batBarOk : widgets.batBarLow
    inactiveBar.setProperty(hmUI.prop.VISIBLE, false)
    activeBar.setProperty(hmUI.prop.VISIBLE, true)
    activeBar.setProperty(hmUI.prop.MORE, {
      x: 192 - (batBar.y + batBar.h),
      y: batBar.x,
      w: batBar.h,
      h: batFilled
    })
  }

  for (index = 0; index < CLOCK.length; index++) {
    showImage(widgets.clock[index], CLOCK[index], clock.charAt(index) === ':' ? 'ckc.png' : 'ck' + clock.charAt(index) + '.png')
  }
  for (index = 0; index < DATE.length; index++) {
    if (index === 7) showImage(widgets.date[index], DATE[index], dateChars[index])
    else if (dateChars[index] === '月') showImage(widgets.date[index], DATE[index], 'dty.png')
    else if (dateChars[index] === '日') showImage(widgets.date[index], DATE[index], 'dtr.png')
    else if (dateChars[index] === '周') showImage(widgets.date[index], DATE[index], 'dtw.png')
    else showImage(widgets.date[index], DATE[index], 'dt' + dateChars[index] + '.png')
  }

  for (index = 0; index < balance.length && index < BALANCE.slots; index++) {
    width = BALANCE.widths[balance.charAt(index)] || 0
    widths.push(width)
    total += width
  }
  left = BALANCE.centerX - Math.floor(total / 2)
  for (index = 0; index < widgets.balance.length; index++) {
    if (index >= balance.length || !BALANCE.widths[balance.charAt(index)]) {
      hideImage(widgets.balance[index])
      continue
    }
    showImage(widgets.balance[index], {
      x: 192 - (BALANCE.top + BALANCE.height),
      y: left,
      w: BALANCE.height,
      h: widths[index]
    }, BALANCE.sources[balance.charAt(index)])
    left += widths[index]
  }

  for (index = 0; index < BARS.length; index++) {
    field = BARS[index]
    block = quota[field.key]
    used = percent(block && typeof block === 'object' ? block[field.row] : null)
    if (used === null) showImage(widgets.percents[index], PERCENTS[index], 'pna.png')
    else showImage(widgets.percents[index], PERCENTS[index], percentSrc(used))
    if (used === null || used === 0) {
      widgets.bars[index].setProperty(hmUI.prop.VISIBLE, false)
      continue
    }
    filled = Math.round(field.w * used / 100)
    if (filled < 1) filled = 1
    widgets.bars[index].setProperty(hmUI.prop.VISIBLE, true)
    widgets.bars[index].setProperty(hmUI.prop.MORE, {
      x: 192 - (field.y + field.h),
      y: field.x,
      w: field.h,
      h: filled
    })
  }
}

var faceDrawn = false

function drawFace() {
  if (faceDrawn) return
  faceDrawn = true
  var level = showLevels()
  var sensor = hmSensor.createSensor(hmSensor.id.TIME)
  var batSensor = null
  var batEvt = undefined
  try {
    batSensor = hmSensor.createSensor(hmSensor.id.BATTERY)
  } catch (error) {}
  var widgets = { bat: [], batBarOk: null, batBarLow: null, clock: [], date: [], balance: [], percents: [], bars: [] }
  var index = 0
  hmUI.createWidget(hmUI.widget.IMG, { x: 0, y: 0, w: 192, h: 490, src: 'bg.png', show_level: level })
  widgets.batBarOk = hmUI.createWidget(hmUI.widget.FILL_RECT, {
    x: 192 - (BATTERY.bar.y + BATTERY.bar.h),
    y: BATTERY.bar.x,
    w: BATTERY.bar.h,
    h: 1,
    color: BATTERY.bar.okColor,
    show_level: level
  })
  widgets.batBarLow = hmUI.createWidget(hmUI.widget.FILL_RECT, {
    x: 192 - (BATTERY.bar.y + BATTERY.bar.h),
    y: BATTERY.bar.x,
    w: BATTERY.bar.h,
    h: 1,
    color: BATTERY.bar.lowColor,
    show_level: level
  })
  for (index = 0; index < BATTERY.slots; index++) {
    widgets.bat.push(hmUI.createWidget(hmUI.widget.IMG, { x: 0, y: 0, w: 1, h: 1, src: 'bt0.png', show_level: level }))
  }
  for (index = 0; index < CLOCK.length; index++) widgets.clock.push(makeImage(CLOCK[index], 'ck0.png', level))
  for (index = 0; index < DATE.length; index++) widgets.date.push(makeImage(DATE[index], 'dt0.png', level))
  for (index = 0; index < BALANCE.slots; index++) {
    widgets.balance.push(hmUI.createWidget(hmUI.widget.IMG, { x: 0, y: 0, w: 1, h: 1, src: 'bl0.png', show_level: level }))
  }
  for (index = 0; index < PERCENTS.length; index++) widgets.percents.push(makeImage(PERCENTS[index], 'pna.png', level))
  for (index = 0; index < BARS.length; index++) {
    widgets.bars.push(hmUI.createWidget(hmUI.widget.FILL_RECT, {
      x: 192 - (BARS[index].y + BARS[index].h),
      y: BARS[index].x,
      w: BARS[index].h,
      h: 1,
      color: BARS[index].color,
      show_level: level
    }))
  }
  paint(widgets, sensor, batSensor, loadQuota())
  hmUI.createWidget(hmUI.widget.WIDGET_DELEGATE, {
    resume_call: function () { paint(widgets, sensor, batSensor, loadQuota()) },
    show_level: level
  })
  try {
    sensor.addEventListener(sensor.event.MINUTEEND, function () { paint(widgets, sensor, batSensor, loadQuota()) })
  } catch (error) {}
  try {
    if (batSensor) {
      batEvt = (batSensor.event && batSensor.event.CHANGE) || (hmSensor.event && hmSensor.event.CHANGE)
      if (batEvt !== undefined) {
        batSensor.addEventListener(batEvt, function () { paint(widgets, sensor, batSensor, loadQuota()) })
      }
    }
  } catch (error) {}
}

try {
  (function () {
    var app = __$$hmAppManager$$__.currentApp
    var current = app.current
    new DeviceRuntimeCore.WidgetFactory(new DeviceRuntimeCore.HmDomApi(app, current), 'quota')
    current.module = DeviceRuntimeCore.WatchFace({
      init_view: function () {
        drawFace()
      },
      onInit: function () {
        this.init_view()
      },
      build: function () {
        this.init_view()
      },
      onReady: function () {},
      onShow: function () {},
      onHide: function () {},
      onDestory: function () {
        faceDrawn = false
      },
      onDestroy: function () {
        faceDrawn = false
      }
    })
  })()
} catch (error) {
  console.log(error)
}
""" % (battery_json, clock_json, date_json, balance_json, percent_json, ",".join(bars))


def pad_src(used):
    if used is None:
        return "pna.png"
    return f"p{int(used):03d}.png"


def main():
    probe = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    probe.putpixel((10, 20), (255, 0, 0))
    turned = probe.rotate(270, expand=True)
    if turned.size != (HEIGHT, WIDTH) or turned.getpixel((HEIGHT - 1 - 20, 10)) != (255, 0, 0):
        raise RuntimeError("180° rotation no longer matches the device mapping")

    ASSETS.mkdir(exist_ok=True)
    chrome = draw_chrome()
    background, _ = place(chrome, 0, 0)
    # place() rotates the whole chrome; its box origin is the rotated image origin.
    if background.size != (HEIGHT, WIDTH):
        raise RuntimeError(background.size)
    save(background, "bg.png")

    battery_font = font(16, True)
    clock_font = font(54, True)
    date_font = cjk(18, True)
    balance_font = font(36, True)
    percent_font = font(25, True)
    white = (200, 200, 200, 255)
    muted = (145, 145, 145, 255)

    bat_chars = list("0123456789%-")
    bat_sources = {}
    bat_low_sources = {}
    bat_widths = {}
    _, _, bat_height = line_metrics(battery_font)
    bat_ink = battery_font.getbbox("80%")
    bat_ink_mid = (bat_ink[1] + bat_ink[3]) / 2.0
    bat_top = int(round((BATTERY_ICON["y"] + (BATTERY_ICON["h"] - 1) / 2.0) - bat_ink_mid))
    for char in bat_chars:
        suffix = {"%": "pct", "-": "dash"}.get(char, char)
        normal_img = glyph(battery_font, char, white)
        low_img = glyph(battery_font, char, BATTERY_FILL["low_color"])
        normal_name = f"bt{suffix}.png"
        low_name = f"br{suffix}.png"
        save(normal_img.rotate(270, expand=True), normal_name)
        save(low_img.rotate(270, expand=True), low_name)
        bat_sources[char] = normal_name
        bat_low_sources[char] = low_name
        bat_widths[char] = normal_img.width
    battery_meta = {
        "slots": 4,
        "left": BATTERY_TEXT["x"],
        "top": bat_top,
        "height": bat_height,
        "widths": bat_widths,
        "sources": bat_sources,
        "lowSources": bat_low_sources,
        "bar": {
            "x": BATTERY_FILL["x"],
            "y": BATTERY_FILL["y"],
            "w": BATTERY_FILL["w"],
            "h": BATTERY_FILL["h"],
            "okColor": int(js_color(BATTERY_FILL["ok_color"]), 16),
            "lowColor": int(js_color(BATTERY_FILL["low_color"]), 16),
            "lowThreshold": BATTERY_FILL["low_threshold"],
        },
    }

    digit_width = max(glyph(clock_font, str(number), white).width for number in range(10))
    clock_digits = [cell(clock_font, str(number), white, digit_width) for number in range(10)]
    colon = glyph(clock_font, ":", white)
    for number, image in enumerate(clock_digits):
        save(image.rotate(270, expand=True), f"ck{number}.png")
    save(colon.rotate(270, expand=True), "ckc.png")
    clock_pieces = [clock_digits[8], clock_digits[8], colon, clock_digits[8], clock_digits[8]]
    left, top = group_origin(clock_pieces, CLOCK_CENTER)
    clock_rects = []
    cursor = left
    for piece in clock_pieces:
        _turned, rect = place(piece, cursor, top)
        clock_rects.append(rect)
        cursor += piece.width

    date_digit_width = max(glyph(date_font, str(number), white).width for number in range(10))
    date_digits = [cell(date_font, str(number), white, date_digit_width) for number in range(10)]
    for number, image in enumerate(date_digits):
        save(image.rotate(270, expand=True), f"dt{number}.png")
    marks = {"月": "dty.png", "日": "dtr.png", "周": "dtw.png"}
    mark_images = {}
    for char, name in marks.items():
        mark_images[char] = glyph(date_font, char, muted)
        save(mark_images[char].rotate(270, expand=True), name)
    week_width = max(glyph(date_font, char, muted).width for char in WEEKDAYS)
    week_images = []
    for index, char in enumerate(WEEKDAYS):
        image = cell(date_font, char, muted, week_width)
        week_images.append(image)
        save(image.rotate(270, expand=True), f"w{chr(ord('a') + index)}.png")
    space = max(5, int(round(date_font.getlength(" "))))
    # "00月00日" + one space + "周" + weekday. Spaces are gaps, not widgets.
    date_pieces = [
        date_digits[1], date_digits[1], mark_images["月"], date_digits[1], date_digits[7], mark_images["日"],
        mark_images["周"], week_images[1],
    ]
    gap_after = [0, 0, 0, 0, 0, space, 0, 0]
    total = sum(piece.width for piece in date_pieces) + sum(gap_after)
    date_left = int(round(DATE_CENTER[0] - total / 2))
    date_top = int(round(DATE_CENTER[1] - date_pieces[0].height / 2))
    date_rects = []
    cursor = date_left
    for piece, gap in zip(date_pieces, gap_after):
        _turned, rect = place(piece, cursor, date_top)
        date_rects.append(rect)
        cursor += piece.width + gap

    balance_chars = list("0123456789¥$.-")
    balance_sources = {}
    balance_widths = {}
    _, _, balance_height = line_metrics(balance_font)
    for char in balance_chars:
        image = glyph(balance_font, char, white)
        suffix = {
            "¥": "yen",
            "$": "usd",
            ".": "dot",
            "-": "dash",
        }.get(char, char)
        name = f"bl{suffix}.png"
        save(image.rotate(270, expand=True), name)
        balance_sources[char] = name
        balance_widths[char] = image.width
    balance_meta = {
        "slots": 10,
        "centerX": BALANCE_CENTER[0],
        "top": int(round(BALANCE_CENTER[1] - balance_height / 2)),
        "height": balance_height,
        "widths": balance_widths,
        "sources": balance_sources,
    }

    percent_images, percent_width, percent_height = render_percents(percent_font, white)
    for _value, (image, name) in percent_images.items():
        save(image.rotate(270, expand=True), name)
    percent_rects = []
    for spec in CARDS:
        x, y = spec["origin"]
        for index in range(2):
            row = y + 43 + index * 28
            lx = x + CARD_W - 7 - percent_width
            ly = int(round(row - percent_height / 2))
            _turned, rect = place(percent_images[0][0], lx, ly)
            percent_rects.append(rect)

    bar_tracks = tracks()
    (ROOT / "watchface" / "index.js").write_text(
        js(battery_meta, clock_rects, date_rects, balance_meta, percent_rects, bar_tracks),
        encoding="utf-8",
    )

    picture = icon()
    picture.save(ASSETS / "icon.png")
    shutil.copy(QUOTA, ASSETS / "quota.json")
    for stale in (ROOT / "assets").glob("*.png"):
        stale.unlink()

    check = chrome.copy()
    direct_bars = ImageDraw.Draw(check)
    sample_bat = SAMPLE["battery"]
    bat_low = sample_bat <= BATTERY_FILL["low_threshold"]
    bat_color = BATTERY_FILL["low_color"] if bat_low else BATTERY_FILL["ok_color"]
    bat_src_map = bat_low_sources if bat_low else bat_sources
    bat_filled = max(1, int(round(BATTERY_FILL["w"] * sample_bat / 100)))
    direct_bars.rectangle(
        (
            BATTERY_FILL["x"],
            BATTERY_FILL["y"],
            BATTERY_FILL["x"] + bat_filled - 1,
            BATTERY_FILL["y"] + BATTERY_FILL["h"] - 1,
        ),
        fill=bat_color,
    )
    cursor = BATTERY_TEXT["x"]
    for char in f"{sample_bat}%":
        image = Image.open(ASSETS / bat_src_map[char]).rotate(90, expand=True)
        check.alpha_composite(image, (cursor, bat_top))
        cursor += bat_widths[char]
    cursor = left
    for piece in (clock_digits[2], clock_digits[1], colon, clock_digits[0], clock_digits[8]):
        check.alpha_composite(piece, (cursor, top))
        cursor += piece.width
    cursor = date_left
    for piece, gap in zip(date_pieces, gap_after):
        check.alpha_composite(piece, (cursor, date_top))
        cursor += piece.width + gap
    sample_balance = "¥" + SAMPLE["deepseek"]
    balance_total = sum(balance_widths[char] for char in sample_balance)
    cursor = BALANCE_CENTER[0] - balance_total // 2
    balance_top = balance_meta["top"]
    for char in sample_balance:
        image = Image.open(ASSETS / balance_sources[char]).rotate(90, expand=True)
        check.alpha_composite(image, (cursor, balance_top))
        cursor += balance_widths[char]
    for track, values_key in zip(bar_tracks, [item for spec in CARDS for item in SAMPLE[spec["key"]]]):
        if not values_key:
            continue
        filled = max(1, int(round(track["w"] * values_key / 100)))
        direct_bars.rectangle(
            (track["x"], track["y"], track["x"] + filled - 1, track["y"] + track["h"] - 1),
            fill=track["color"],
        )
    for rect_index, track in enumerate(bar_tracks):
        value = SAMPLE[track["key"]][0 if track["row"] == "five_hour" else 1]
        image = percent_images[value][0]
        box = device_box_to_landscape(percent_rects[rect_index], image.size)
        check.alpha_composite(image, (box[0], box[1]))

    device = background.copy()
    device_draw = ImageDraw.Draw(device)
    bat_rect = device_box(BATTERY_FILL["x"], BATTERY_FILL["y"], bat_filled, BATTERY_FILL["h"])
    device_draw.rectangle(
        (bat_rect["x"], bat_rect["y"], bat_rect["x"] + bat_rect["w"] - 1, bat_rect["y"] + bat_rect["h"] - 1),
        fill=bat_color,
    )
    cursor = BATTERY_TEXT["x"]
    for char in f"{sample_bat}%":
        upright = Image.open(ASSETS / bat_src_map[char]).rotate(90, expand=True)
        turned_piece, rect = place(upright, cursor, bat_top)
        device.alpha_composite(turned_piece, (rect["x"], rect["y"]))
        cursor += bat_widths[char]
    cursor = left
    for piece in (clock_digits[2], clock_digits[1], colon, clock_digits[0], clock_digits[8]):
        turned_piece, rect = place(piece, cursor, top)
        device.alpha_composite(turned_piece, (rect["x"], rect["y"]))
        cursor += piece.width
    cursor = date_left
    for piece, gap in zip(date_pieces, gap_after):
        turned_piece, rect = place(piece, cursor, date_top)
        device.alpha_composite(turned_piece, (rect["x"], rect["y"]))
        cursor += piece.width + gap
    cursor = BALANCE_CENTER[0] - balance_total // 2
    for char in sample_balance:
        upright = Image.open(ASSETS / balance_sources[char]).rotate(90, expand=True)
        turned_piece, rect = place(upright, cursor, balance_top)
        device.alpha_composite(turned_piece, (rect["x"], rect["y"]))
        cursor += balance_widths[char]
    for track in bar_tracks:
        value = SAMPLE[track["key"]][0 if track["row"] == "five_hour" else 1]
        if not value:
            continue
        filled = max(1, int(round(track["w"] * value / 100)))
        rect = device_box(track["x"], track["y"], filled, track["h"])
        device_draw.rectangle((rect["x"], rect["y"], rect["x"] + rect["w"] - 1, rect["y"] + rect["h"] - 1), fill=track["color"])
    for rect_index, track in enumerate(bar_tracks):
        value = SAMPLE[track["key"]][0 if track["row"] == "five_hour" else 1]
        turned_piece = percent_images[value][0].rotate(270, expand=True)
        rect = percent_rects[rect_index]
        device.alpha_composite(turned_piece, (rect["x"], rect["y"]))

    restored = device.rotate(90, expand=True)
    if restored.size != check.size:
        raise RuntimeError(f"restored {restored.size} != {check.size}")
    diff = 0
    for y in range(check.height):
        for x in range(check.width):
            a = check.getpixel((x, y))
            b = restored.getpixel((x, y))
            diff = max(diff, max(abs(a[i] - b[i]) for i in range(4)))
    preview_dir = ROOT / "build"
    preview_dir.mkdir(exist_ok=True)
    check.save(preview_dir / "band7-mapping-check.png")
    device.save(preview_dir / "band7-device-preview.png")
    rgb_sum = 0
    lit_pixels = 0
    for r, g, b, _a in check.getdata():
        if r or g or b:
            lit_pixels += 1
            rgb_sum += r + g + b
    total_pixels = WIDTH * HEIGHT
    opr = rgb_sum / (total_pixels * 3 * 255)
    print(f"mapping-diff={diff} opr={opr:.4f} lit-ratio={lit_pixels / total_pixels:.4f}")
    if diff:
        raise RuntimeError(f"device mapping drifted by {diff}")
    if opr > 0.10:
        raise RuntimeError(f"AOD OPR {opr:.4f} exceeds 10% threshold")


def device_box_to_landscape(rect, upright_size):
    # Inverse of place(): device y is landscape x, device x is the flipped landscape y.
    return (rect["y"], HEIGHT - (rect["x"] + rect["w"]))


if __name__ == "__main__":
    main()
