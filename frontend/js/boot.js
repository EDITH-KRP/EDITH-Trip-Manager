(function () {
  var docEl = document.documentElement;
  try {
    localStorage.removeItem("edith_token");
    localStorage.removeItem("edith_user");
  } catch (_) {}

  try {
    var path = (window.location.pathname || "/").toLowerCase();
    var mode = new URLSearchParams(window.location.search).get("mode");
    var route = (path === "/guest" || mode === "guest")
      ? "guest"
      : ((path === "/demo" || mode === "demo") ? "demo" : "app");
    docEl.setAttribute("data-boot-route", route);

    if (route === "app") {
      var tok = sessionStorage.getItem("edith_token");
      var usr = sessionStorage.getItem("edith_user");
      if (tok && usr) {
        var parts = tok.split(".");
        if (parts.length === 3) {
          var b64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
          while (b64.length % 4) b64 += "=";
          var claims = JSON.parse(atob(b64));
          if (claims && (!claims.exp || claims.exp * 1000 > Date.now())) {
            docEl.setAttribute("data-boot-has-session", "1");
          } else {
            sessionStorage.removeItem("edith_token");
            sessionStorage.removeItem("edith_user");
          }
        }
      }
    }
  } catch (_) {
    docEl.setAttribute("data-boot-route", "app");
  }
})();
