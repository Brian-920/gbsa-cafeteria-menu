// 자동 생성 파일 — scripts/generate_site.py 가 매주 배포 시점마다 다시 씀.
// CACHE_VERSION이 바뀌면(=매주 월요일 재배포) 아래 activate 단계에서
// 이전 주 캐시를 지우고 새 캐시로 자동 교체한다.
const CACHE_VERSION = "20261228131800";
const CACHE_NAME = "gbsa-menu-" + CACHE_VERSION;
// 글꼴 전용 캐시 — 매주 교체하지 않는다(글꼴 파일 이름에 버전이 들어 있음).
const FONT_CACHE = "gbsa-menu-fonts-v1";
const PRECACHE_URLS = ["./", "index.html", "styles.css", "manifest.json", "icons/icon-192.png", "icons/icon-512.png", "icons/icon-maskable-512.png", "icons/apple-touch-icon.png", "icons/favicon-v2.svg", "icons/favicon-v2.png"];
const FONT_HOSTS = ["fonts.googleapis.com", "fonts.gstatic.com"];

// 새 버전의 파일을 받아 캐시에 넣는다. 주소에 버전을 붙여(?v=...) 항상 서버에서 새로 받는다.
// cache.addAll(주소)을 그대로 쓰면 브라우저가 10분간(GitHub Pages의 max-age=600) 보관 중인
// 이전 index.html을 재사용해, 새 버전 캐시에 옛 식단표가 들어가고 다음 배포까지 새로고침해도
// 바뀌지 않는다(2026-12-28 재현 확인).
function precache(cache) {
  return Promise.all(PRECACHE_URLS.map(function (url) {
    return fetch(url + "?v=" + CACHE_VERSION).then(function (response) {
      if (!response.ok) throw new Error(url + " " + response.status);
      return cache.put(url, response);
    });
  }));
}

self.addEventListener("install", function (event) {
  event.waitUntil(
    caches.open(CACHE_NAME).then(precache).then(function () {
      return self.skipWaiting();
    })
  );
});

self.addEventListener("activate", function (event) {
  event.waitUntil(
    caches.keys().then(function (keys) {
      return Promise.all(
        keys
          .filter(function (key) { return key !== CACHE_NAME && key !== FONT_CACHE; })
          .map(function (key) { return caches.delete(key); })
      );
    }).then(function () {
      return self.clients.claim();
    })
  );
});

function staleWhileRevalidate(request) {
  return caches.open(CACHE_NAME).then(function (cache) {
    return cache.match(request).then(function (cached) {
      var networkFetch = fetch(request).then(function (response) {
        if (response && response.status === 200) {
          cache.put(request, response.clone());
        }
        return response;
      }).catch(function () { return cached; });
      return cached || networkFetch;
    });
  });
}

function cacheFirst(cacheName, request) {
  return caches.open(cacheName).then(function (cache) {
    return cache.match(request).then(function (cached) {
      return cached || fetch(request).then(function (response) {
        if (response && response.status === 200) {
          cache.put(request, response.clone());
        }
        return response;
      });
    });
  });
}

self.addEventListener("fetch", function (event) {
  var request = event.request;
  if (request.method !== "GET") return;

  var url = new URL(request.url);

  // 페이지 이동(주소창 진입, 새로고침 등): 캐시 우선, 네트워크는 폴백.
  // 매주 배포 시 CACHE_VERSION이 바뀌어 캐시가 자동 교체되므로
  // 평소에는 서버 요청 없이 즉시 로드된다.
  if (request.mode === "navigate") {
    event.respondWith(
      caches.match("index.html").then(function (cached) {
        return cached || fetch(request);
      })
    );
    return;
  }

  // 저장소 안의 글꼴: 글꼴 전용 캐시에서 꺼내 쓴다(매주 다시 받지 않음).
  if (url.origin === self.location.origin && url.pathname.indexOf("/fonts/") !== -1) {
    event.respondWith(cacheFirst(FONT_CACHE, request));
    return;
  }

  // 구글 폰트(예전 버전 호환): 자주 안 바뀌므로 캐시 우선 + 백그라운드 갱신.
  if (FONT_HOSTS.indexOf(url.hostname) !== -1) {
    event.respondWith(staleWhileRevalidate(request));
    return;
  }

  // 같은 출처의 정적 자산(css, manifest, 아이콘 등): 캐시 우선.
  if (url.origin === self.location.origin) {
    event.respondWith(
      caches.match(request).then(function (cached) {
        return cached || fetch(request).then(function (response) {
          if (response && response.status === 200) {
            var copy = response.clone();
            caches.open(CACHE_NAME).then(function (cache) { cache.put(request, copy); });
          }
          return response;
        });
      })
    );
  }
});
