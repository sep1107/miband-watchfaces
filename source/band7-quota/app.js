try {
  (function () {
    var app = __$$hmAppManager$$__.currentApp
    app.app = new DeviceRuntimeCore.App({
      globalData: {},
      onCreate: function () {},
      onShow: function () {},
      onHide: function () {},
      onDestory: function () {},
      onError: function () {},
      onPageNotFound: function () {},
      onUnhandledRejection: function () {}
    })
  })()
} catch (error) {
  console.log(error)
}
