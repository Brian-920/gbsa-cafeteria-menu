"""
[6단계] 웹페이지 생성 스크립트 (v5 — 토스 스타일 참고 개선안 적용)

이 스크립트는 순수 "렌더러"다. 분류/예외처리/공휴일 판정은 모두
merge_archive.py에서 끝내고, data/archive.json에 정리된 결과만 그림으로 그린다.

v5에서 바뀐 것 (화면만 바뀌고, 데이터 구조·수집 파이프라인은 그대로다):
- 사용자가 검토/승인한 목업(모바일·PWA 메인, 공휴일, 임시 운영 안내, 데스크톱,
  홈 화면 추가 바텀시트, 수저 아이콘)을 프로덕션에 이식했다.
- 모바일: 건물별 아코디언 → 상단 식당 탭(GBSA / R&DB센터 / 나노기술원).
  마지막으로 본 식당은 브라우저에 기억한다(localStorage: gbsa_menu_facility).
- 날짜: 월~금 한 줄 + 주 단위 이동(‹ ›). 아카이브 전체 기간을 계속 거슬러 볼 수 있다.
  기본 날짜 규칙(오늘 → 없으면 오늘 이전 가장 최근 날짜)은 v4와 같다.
- 메뉴: 그룹의 첫 항목(메인 요리)을 크게, 나머지는 한 줄에 하나씩 세로로.
  플러스바·음료·Take Out 등 곁들임 그룹은 한 카드에 모은다.
- 공휴일, 임시 운영 안내(notice / layout 'list'), 석식 미운영은 새 모양으로 그대로 표시.
- 홈 화면 추가 안내: 상단 배너 → 아래에서 올라오는 바텀시트(모션 포함).
  표시 조건·설치 동작·'다시 보지 않기' 저장 키는 v4와 같다.
- 글꼴: 외부 구글 폰트 대신 저장소 안의 한글 글꼴(assets/fonts)을 쓴다.
  서비스 워커가 별도 캐시에 보관해 매주 다시 내려받지 않는다.
"""

import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

ARCHIVE_PATH = Path(__file__).parent.parent / "data" / "archive.json"
SITE_DIR = Path(__file__).parent.parent / "output" / "site"
ASSETS_DIR = Path(__file__).parent.parent / "assets"

KST = timezone(timedelta(hours=9))

# 글꼴 파일. 이름에 버전(-v1)을 붙여 두었다 — 글꼴을 바꿀 때는 파일 이름을 -v2로
# 바꾸면 서비스 워커의 글꼴 캐시가 새 파일을 따로 받는다.
FONT_FILE = "GBSAMenuSans-v1.woff2"

# 서비스 워커가 캐시할 정적 자산 목록 (sw.js 기준 상대경로).
# 매주 배포 때마다 CACHE_VERSION이 바뀌므로, 이 목록 자체는 안 바뀌어도
# 브라우저는 새 버전의 캐시로 자동 교체한다.
# (글꼴은 용량이 커서 여기 넣지 않고, 아래 FONT_CACHE에 한 번만 받아 계속 쓴다.)
SW_PRECACHE_URLS = [
    "./",
    "index.html",
    "styles.css",
    "manifest.json",
    "icons/icon-192.png",
    "icons/icon-512.png",
    "icons/icon-maskable-512.png",
    "icons/apple-touch-icon.png",
    "icons/favicon-v2.svg",
    "icons/favicon-v2.png",
]

SW_TEMPLATE = """// 자동 생성 파일 — scripts/generate_site.py 가 매주 배포 시점마다 다시 씀.
// CACHE_VERSION이 바뀌면(=매주 월요일 재배포) 아래 activate 단계에서
// 이전 주 캐시를 지우고 새 캐시로 자동 교체한다.
const CACHE_VERSION = "__SW_CACHE_VERSION__";
const CACHE_NAME = "gbsa-menu-" + CACHE_VERSION;
// 글꼴 전용 캐시 — 매주 교체하지 않는다(글꼴 파일 이름에 버전이 들어 있음).
const FONT_CACHE = "gbsa-menu-fonts-v1";
const PRECACHE_URLS = __SW_PRECACHE_URLS_JSON__;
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
"""

CHANNEL_ORDER = ["gbsa", "rdb_center", "nano_gaeram"]


def build_menu_data(archive: dict) -> dict:
    """archive.json(day가 dict)을 프론트에서 쓰기 좋은 형태(day가 정렬된 list)로 변환."""
    menu_data = {}
    for name, channel in archive.items():
        days = sorted(channel.get("days", {}).values(), key=lambda d: d["date"])
        menu_data[name] = {
            "label": channel.get("label", name),
            "post_url": channel.get("post_url"),
            "days": days,
        }
    return menu_data


# 수저 아이콘 (승인된 목업 ①안). 웹/앱 머리글, 바텀시트에 같은 그림을 쓴다.
# 홈 화면 아이콘 PNG(assets/icons)도 같은 그림으로 만들었다.
BRAND_ICON_SVG = (
    '<svg viewBox="0 0 48 48" aria-hidden="true" focusable="false">'
    '<rect width="48" height="48" rx="12" fill="#3182F6"></rect>'
    '<ellipse cx="18.5" cy="15.5" rx="5.2" ry="7" fill="#FFFFFF"></ellipse>'
    '<rect x="17.1" y="20" width="2.8" height="19" rx="1.4" fill="#FFFFFF"></rect>'
    '<path d="M28.6 9L29.6 39M34.4 9L32.4 39" fill="none" stroke="#FFFFFF" stroke-width="2.8" stroke-linecap="round"></path>'
    "</svg>"
)

# 템플릿은 raw 문자열이다(JS 정규식의 역슬래시를 그대로 쓰기 위해).
PAGE_TEMPLATE = r"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, viewport-fit=cover">
<title>광교테크노밸리 구내식당 식단표</title>
<link rel="manifest" href="manifest.json">
<link rel="apple-touch-icon" href="icons/apple-touch-icon.png">
<!-- 파비콘은 이름에 버전(-v2)을 붙였다: 브라우저가 같은 주소의 탭 아이콘을 오래 기억하므로,
     그림을 바꿀 때는 파일 이름을 바꿔야 예전 아이콘이 남지 않는다. -->
<link rel="icon" href="icons/favicon-v2.svg" type="image/svg+xml">
<link rel="icon" href="icons/favicon-v2.png" sizes="48x48" type="image/png">
<meta name="theme-color" content="#FFFFFF">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="구내식당 식단표">
<link rel="preload" href="fonts/__FONT_FILE__" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="styles.css">
<!-- Google Analytics (GA4) -->
<script async src="https://www.googletagmanager.com/gtag/js?id=G-MVMH3JR6LL"></script>
<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){dataLayer.push(arguments);}
  gtag('js', new Date());
  gtag('config', 'G-MVMH3JR6LL');
</script>
</head>
<body>

<header class="top">
  <div class="top-in">
    <div class="topbar">
      <div class="brand">__BRAND_ICON__<span class="m-only">구내식당</span><span class="d-only">광교테크노밸리 구내식당</span></div>
      <span class="updated d-only">__UPDATED_AT__ 업데이트</span>
      <a id="topPostLink" class="icon-btn press m-only" href="#" target="_blank" rel="noopener" aria-label="카카오톡 원본 게시글 열기" hidden>
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 4h6v6"></path><path d="M20 4l-9 9"></path><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"></path></svg>
      </a>
    </div>
    <div class="hero-row">
      <div class="hero">
        <p id="caption" class="caption"></p>
        <h1 id="headline" class="headline">식단표를 불러오는 중이에요</h1>
      </div>
      <div class="week">
        <div class="week-head">
          <span id="weekLabel" class="week-label"></span>
          <div class="week-nav">
            <button type="button" class="icon-btn press" data-action="prev-week" aria-label="이전 주">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 6l-6 6 6 6"></path></svg>
            </button>
            <button type="button" class="icon-btn press" data-action="next-week" aria-label="다음 주">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6"></path></svg>
            </button>
          </div>
        </div>
        <div id="dayStrip" class="day-strip" role="group" aria-label="날짜 선택"></div>
      </div>
    </div>
    <div id="tabs" class="seg m-only" role="group" aria-label="식당 선택"></div>
  </div>
</header>

<main id="content" class="wrap content"></main>

<footer class="wrap foot">
  <p>식당 사정에 따라 메뉴가 바뀔 수 있어요. 정확한 내용은 원본 게시글을 확인해 주세요.</p>
  <p class="m-only">__UPDATED_AT__ 업데이트</p>
</footer>

<!-- 홈 화면 추가 바텀시트 (v4의 설치 배너를 대체 — 표시 조건/저장 키는 같다) -->
<div id="installSheet" class="sheet-root" hidden>
  <div class="sheet-scrim" data-sheet-close></div>
  <div class="sheet" role="dialog" aria-modal="true" aria-labelledby="sheetTitle" tabindex="-1">
    <div class="sheet-handle-area"><span class="sheet-handle"></span></div>
    <div class="sheet-icon sheet-stagger">__BRAND_ICON__</div>
    <h2 id="sheetTitle" class="sheet-title sheet-stagger">홈 화면에 추가하면<br>앱처럼 바로 열 수 있어요</h2>
    <ul class="sheet-list sheet-stagger">
      <li><span class="sheet-list-ic"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M13 3L5 14h6l-1 7 8-11h-6z"></path></svg></span>한 번 열면 인터넷이 느려도 바로 떠요</li>
      <li><span class="sheet-list-ic"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 21s-7-5.5-7-11a7 7 0 0 1 14 0c0 5.5-7 11-7 11z"></path><circle cx="12" cy="10" r="2.5"></circle></svg></span>자주 가는 식당을 기억해서 먼저 보여줘요</li>
      <li><span class="sheet-list-ic"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-3-6.7"></path><path d="M21 4v5h-5"></path></svg></span>매주 월요일, 새 메뉴로 알아서 바뀌어요</li>
    </ul>
    <p id="sheetIosGuide" class="sheet-guide sheet-stagger" hidden>Safari 아래쪽 공유 버튼을 누른 뒤 '홈 화면에 추가'를 선택해 주세요.</p>
    <div class="sheet-actions sheet-stagger">
      <button id="sheetLater" type="button" class="btn btn-grey press">다음에 할게요</button>
      <button id="sheetInstall" type="button" class="btn btn-blue press">홈 화면에 추가</button>
    </div>
  </div>
</div>

<script>
const MENU_DATA = __MENU_DATA_JSON__;
const FACILITY_ORDER = __FACILITY_ORDER_JSON__;
</script>
<script>
(function () {
  "use strict";
  var BREAKPOINT = 768;
  var mq = window.matchMedia("(min-width: " + BREAKPOINT + "px)");
  function IS_DESKTOP() { return mq.matches; }

  var WEEKDAY_KR = ["일", "월", "화", "수", "목", "금", "토"];
  // 화면 표시용 이름. 목록에 없는 채널은 archive.json의 label에서 " 구내식당"만 떼어 쓴다.
  var SHORT_NAME = { gbsa: "GBSA", rdb_center: "R&DB센터", nano_gaeram: "나노기술원" };
  var FULL_NAME = { gbsa: "GBSA", rdb_center: "경기R&DB센터", nano_gaeram: "한국나노기술원" };
  var FACILITY_KEY = "gbsa_menu_facility";
  // 곁들임(작은 카드에 모아 보여줄) 그룹 이름. 이 목록에 없는 그룹은 모두 큰 카드로 보여준다
  // → 처음 보는 그룹 이름이 생겨도 메뉴가 숨지 않는다.
  var EXTRA_GROUP = /플러스|plus|음료|take\s*out|현미밥|샐러드|후식/i;
  var CLOSED_TEXT = /미운영|운영하지|운영\s*안|휴무/;

  var ICON = {
    info: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><path d="M12 11v5"></path><path d="M12 7.5v.01"></path></svg>',
    moon: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"></path></svg>',
    calendar: '<svg width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3.5" y="5" width="17" height="15" rx="3"></rect><path d="M3.5 10h17"></path><path d="M8 3v4"></path><path d="M16 3v4"></path><path d="M10 15l1.5 1.5L15 13"></path></svg>',
    chevron: '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#8B95A1" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6"></path></svg>',
    chevronSm: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6"></path></svg>',
    // rules.py notice의 아이콘 이름(Material Symbols 이름)을 같은 뜻의 선 아이콘으로 대응시킨다.
    local_shipping: '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.5 6.5h11v9h-11z"></path><path d="M13.5 9.5h4l3 3.5v2.5h-7"></path><circle cx="7" cy="17.5" r="1.8"></circle><circle cx="17" cy="17.5" r="1.8"></circle></svg>',
    campaign: '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 10v4h3l6 4V6L7 10z"></path><path d="M17 9a4 4 0 0 1 0 6"></path></svg>',
    schedule: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"></circle><path d="M12 7v5l3 2"></path></svg>',
    location_on: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 21s-7-5.5-7-11a7 7 0 0 1 14 0c0 5.5-7 11-7 11z"></path><circle cx="12" cy="10" r="2.5"></circle></svg>',
    restaurant: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 3v8"></path><path d="M4.5 3v4a2.5 2.5 0 0 0 5 0V3"></path><path d="M7 11v10"></path><path d="M17 21V3c-2.5 1-4 3.5-4 7h4"></path></svg>'
  };
  function icon(name, fallback) { return ICON[name] || ICON[fallback || "info"]; }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  // ---------- 날짜 도우미 (브라우저 현지 시각 기준, v4와 동일) ----------
  function pad(n) { return String(n).padStart(2, "0"); }
  function isoOf(dt) { return dt.getFullYear() + "-" + pad(dt.getMonth() + 1) + "-" + pad(dt.getDate()); }
  function parseISO(s) { var p = s.split("-").map(Number); return new Date(p[0], p[1] - 1, p[2]); }
  function todayISO() { return isoOf(new Date()); }
  function addDays(s, n) { var d = parseISO(s); d.setDate(d.getDate() + n); return isoOf(d); }
  function mondayOf(s) { var d = parseISO(s); d.setDate(d.getDate() - (d.getDay() + 6) % 7); return isoOf(d); }
  function weekdayIdx(s) { return (parseISO(s).getDay() + 6) % 7; } // 월=0 … 일=6
  function fmtMD(s) { var d = parseISO(s); return (d.getMonth() + 1) + "월 " + d.getDate() + "일"; }
  function fmtFull(s) { return fmtMD(s) + " " + WEEKDAY_KR[parseISO(s).getDay()] + "요일"; }

  var DAY = {};        // DAY[채널][날짜] = day
  var ALL_DATES = [];  // 3개 건물 날짜 합집합(오름차순)
  var DATE_SET = {};
  var WEEKS = [];      // 데이터가 있는 주의 월요일 목록(오름차순)
  var activeDate = null;
  var activeFacility = null;
  var animateNext = false;

  function shortName(key) { return SHORT_NAME[key] || (MENU_DATA[key].label || key).replace(" 구내식당", ""); }
  function fullName(key) { return FULL_NAME[key] || (MENU_DATA[key].label || key).replace(" 구내식당", ""); }

  function unionDates() {
    var seen = {};
    var all = [];
    FACILITY_ORDER.forEach(function (key) {
      (MENU_DATA[key].days || []).forEach(function (d) {
        if (!seen[d.date]) { seen[d.date] = true; all.push(d.date); }
      });
    });
    return all.sort();
  }

  // 날짜 배열(오름차순 정렬)에서 "오늘"에 해당하는 기본 인덱스를 찾는다. (v4와 동일)
  // 1) 오늘과 정확히 일치하는 날짜가 있으면 그 인덱스.
  // 2) 없으면(주말/공휴일/데이터 누락 등) 오늘보다 이전인 날짜 중 가장 최근 날짜.
  // 3) 오늘보다 이전 날짜가 하나도 없으면(아카이브 시작 전) 가장 이른 날짜.
  function findDefaultIndex(dates, t) {
    if (!dates.length) return 0;
    var exact = dates.indexOf(t);
    if (exact !== -1) return exact;
    for (var i = dates.length - 1; i >= 0; i--) {
      if (dates[i] < t) return i;
    }
    return 0;
  }

  function loadFacility() {
    try {
      var k = localStorage.getItem(FACILITY_KEY);
      if (k && FACILITY_ORDER.indexOf(k) !== -1) return k;
    } catch (e) {}
    return FACILITY_ORDER[0];
  }
  function saveFacility(k) { try { localStorage.setItem(FACILITY_KEY, k); } catch (e) {} }

  function initState() {
    FACILITY_ORDER.forEach(function (key) {
      DAY[key] = {};
      (MENU_DATA[key].days || []).forEach(function (d) { DAY[key][d.date] = d; });
    });
    ALL_DATES = unionDates();
    ALL_DATES.forEach(function (d) {
      DATE_SET[d] = true;
      var m = mondayOf(d);
      if (WEEKS.indexOf(m) === -1) WEEKS.push(m);
    });
    WEEKS.sort();
    var idx = findDefaultIndex(ALL_DATES, todayISO());
    activeDate = ALL_DATES.length ? ALL_DATES[idx] : null;
    activeFacility = loadFacility();
  }

  // 한 주의 칸: 월~금은 항상, 토·일은 데이터가 있을 때만.
  function weekSlots(monday) {
    var slots = [];
    for (var i = 0; i < 7; i++) {
      var d = addDays(monday, i);
      if (i < 5 || DATE_SET[d]) slots.push(d);
    }
    return slots;
  }

  // 그 날짜에 데이터가 있는 건물이 모두 공휴일이면 true
  function isHolidayAll(date) {
    var any = false;
    for (var i = 0; i < FACILITY_ORDER.length; i++) {
      var d = DAY[FACILITY_ORDER[i]][date];
      if (!d) continue;
      if (!d.is_holiday) return false;
      any = true;
    }
    return any;
  }

  function headlineFor(date, holiday) {
    var t = todayISO();
    if (holiday) return date === t ? "오늘은 쉬는 날이에요" : "쉬는 날이에요";
    if (date === t) return "오늘 점심, 뭐 먹을까요?";
    if (date === addDays(t, 1)) return "내일은 이런 메뉴가 나와요";
    return date < t ? "지난 메뉴예요" : "미리 보는 메뉴예요";
  }

  // ---------- 메뉴 조각 ----------
  function stripMealPrefix(name) { return (name || "").replace(/^(중식|석식)\s*/, ""); }
  function nonEmpty(groups) { return (groups || []).filter(function (g) { return g.items && g.items.length > 0; }); }
  function lis(items) { return items.map(function (it) { return "<li>" + esc(it) + "</li>"; }).join(""); }

  function secHead(title, meta, gapTop, tag) {
    tag = tag || "h2";
    return (
      '<div class="sec-head' + (gapTop ? " gap-top" : "") + '">' +
        "<" + tag + ' class="sec-title">' + esc(title) + "</" + tag + ">" +
        (meta ? '<span class="sec-meta">' + esc(meta) + "</span>" : "") +
      "</div>"
    );
  }

  function noteRow(iconName, text) {
    return '<div class="note-row"><span class="note-ic">' + icon(iconName) + "</span><span>" + esc(text) + "</span></div>";
  }

  // 코너 카드: 첫 항목 = 메인 요리(크게), 나머지는 한 줄에 하나씩
  function cornerCard(g, grey, fallbackName) {
    var name = stripMealPrefix(g.group_name) || fallbackName;
    var rest = g.items.slice(1);
    return (
      '<div class="card">' +
        '<span class="chip' + (grey ? " is-grey" : "") + '">' + esc(name) + "</span>" +
        '<p class="main-dish">' + esc(g.items[0]) + "</p>" +
        (rest.length ? '<ul class="sides">' + lis(rest) + "</ul>" : "") +
      "</div>"
    );
  }

  function extrasBlock(groups) {
    if (!groups.length) return "";
    return (
      '<div class="extras">' +
        groups.map(function (g) {
          return (
            '<div class="extra-row">' +
              '<span class="extra-name">' + esc(stripMealPrefix(g.group_name)) + "</span>" +
              '<ul class="extra-items">' + lis(g.items) + "</ul>" +
            "</div>"
          );
        }).join("") +
      "</div>"
    );
  }

  function lunchSection(day, tag) {
    var groups = nonEmpty(day.lunch_groups);
    if (!groups.length) return secHead("점심", "", false, tag) + noteRow("info", "점심 메뉴 정보가 없어요");
    var mains = groups.filter(function (g) { return !EXTRA_GROUP.test(stripMealPrefix(g.group_name)); });
    var extras = groups.filter(function (g) { return EXTRA_GROUP.test(stripMealPrefix(g.group_name)); });
    if (!mains.length) { mains = extras; extras = []; }
    var meta = mains.length + "개 코너" + (extras.length ? " · 곁들임 " + extras.length : "");
    return (
      secHead("점심", meta, false, tag) +
      mains.map(function (g) { return cornerCard(g, false, "점심"); }).join("") +
      extrasBlock(extras)
    );
  }

  function dinnerSection(day, tag) {
    var groups = nonEmpty(day.dinner_groups);
    var head = secHead("저녁", "", true, tag);
    if (!groups.length) return head + noteRow("moon", "저녁 메뉴 정보가 없어요");
    var text = groups.map(function (g) { return g.items.join(" "); }).join(" ");
    var short = groups.every(function (g) { return g.items.length <= 2; });
    if (short && CLOSED_TEXT.test(text)) return head + noteRow("moon", "저녁은 운영하지 않아요");
    return head + groups.map(function (g) { return cornerCard(g, true, "저녁"); }).join("");
  }

  // layout: 'list' — 푸드트럭처럼 그룹이 많고 항목이 짧을 때 (rules.py CHANNEL_SPECIAL_PERIODS)
  function listLunchSection(day, tag) {
    var groups = nonEmpty(day.lunch_groups);
    if (!groups.length) return secHead("점심", "", false, tag) + noteRow("info", "점심 메뉴 정보가 없어요");
    var cards = groups.map(function (g, i) {
      var title = (g.group_name || "").replace(/\s*\d+$/, "") || g.group_name || "";
      return (
        '<div class="truck">' +
          '<div class="truck-head">' +
            '<span class="truck-name"><span class="truck-no">' + (i + 1) + "</span>" + esc(title) + "</span>" +
            (g.tag ? '<span class="chip is-orange">' + esc(g.tag) + "</span>" : "") +
          "</div>" +
          '<ul class="sides">' + lis(g.items) + "</ul>" +
        "</div>"
      );
    }).join("");
    return secHead("점심", groups.length + "대 운영", false, tag) + '<div class="truck-grid">' + cards + "</div>";
  }

  // 임시 운영 안내 카드 (rules.py의 CHANNEL_SPECIAL_PERIODS -> day.notice)
  function noticeCard(notice) {
    if (!notice || !notice.title) return "";
    // subtitle은 문자열 또는 줄 목록(배열) — 배열이면 줄마다 문단을 나눈다.
    var subtitle = [].concat(notice.subtitle || []).map(function (line) {
      return '<p class="notice-sub">' + esc(line) + "</p>";
    }).join("");
    var info = (notice.info || []).map(function (row) {
      return (
        "<li>" +
          '<span class="notice-info-ic">' + icon(row.icon) + "</span>" +
          '<span class="notice-info-label">' + esc(row.label || "") + "</span>" +
          '<span class="notice-info-text">' + esc(row.text) + "</span>" +
        "</li>"
      );
    }).join("");
    return (
      '<div class="notice">' +
        '<div class="notice-head">' +
          '<span class="notice-ic">' + icon(notice.icon, "campaign") + "</span>" +
          '<div><p class="notice-title">' + esc(notice.title) + "</p>" + subtitle + "</div>" +
        "</div>" +
        (info ? '<ul class="notice-info">' + info + "</ul>" : "") +
        (notice.footnote ? '<p class="notice-foot">' + esc(notice.footnote) + "</p>" : "") +
      "</div>"
    );
  }

  // 공휴일 다음으로 메뉴가 있는 날 (모바일 '다음 영업일 메뉴 보기' 버튼용)
  function nextOpenDate(key, from) {
    for (var i = 0; i < ALL_DATES.length; i++) {
      var d = ALL_DATES[i];
      if (d <= from) continue;
      var day = DAY[key][d];
      if (day && !day.is_holiday && nonEmpty(day.lunch_groups).length) return d;
    }
    return null;
  }

  function holidayCard(key, day, withButton) {
    var next = withButton ? nextOpenDate(key, day.date) : null;
    return (
      '<div class="holiday">' +
        '<span class="holiday-ic">' + ICON.calendar + "</span>" +
        '<p class="holiday-title">' + esc(day.holiday_name || "공휴일") + "</p>" +
        '<p class="holiday-sub">구내식당이 운영되지 않아요.' + (withButton && !next ? "<br>새 메뉴가 올라오면 바로 보여드릴게요." : "") + "</p>" +
        (next ? '<button type="button" class="btn btn-blue press" data-action="date" data-date="' + next + '">' + esc(fmtFull(next)) + " 메뉴 보기</button>" : "") +
      "</div>"
    );
  }

  function dayContent(key, day, desktop) {
    var tag = desktop ? "h3" : "h2";
    if (!day) return noteRow("info", "아직 이 날의 메뉴가 올라오지 않았어요");
    if (day.is_holiday) return holidayCard(key, day, !desktop);
    return (
      noticeCard(day.notice) +
      (day.layout === "list" ? listLunchSection(day, tag) : lunchSection(day, tag)) +
      dinnerSection(day, tag)
    );
  }

  // ---------- 화면 그리기 ----------
  function renderDayStrip(slots) {
    var t = todayISO();
    return slots.map(function (d) {
      var has = !!DATE_SET[d];
      var sel = d === activeDate;
      var today = d === t;
      var hol = has && isHolidayAll(d);
      var label = today ? "오늘" : (hol ? "휴무" : WEEKDAY_KR[parseISO(d).getDay()]);
      var cls = "day press" + (sel ? " is-sel" : "") + (!sel && today ? " is-today" : "");
      var aria = fmtFull(d) + (today ? ", 오늘" : "") + (hol ? ", 휴무" : "") + (has ? "" : ", 메뉴 없음");
      return (
        '<button type="button" class="' + cls + '" data-action="date" data-date="' + d + '"' +
          ' aria-pressed="' + sel + '" aria-label="' + esc(aria) + '"' + (has ? "" : " disabled") + ">" +
          '<span class="day-w">' + label + "</span>" +
          '<span class="day-n">' + parseISO(d).getDate() + "</span>" +
        "</button>"
      );
    }).join("");
  }

  function renderTabs() {
    return FACILITY_ORDER.map(function (key) {
      var sel = key === activeFacility;
      return (
        '<button type="button" class="seg-btn press' + (sel ? " is-sel" : "") + '" data-action="facility" data-key="' + esc(key) + '" aria-pressed="' + sel + '">' +
          esc(shortName(key)) +
        "</button>"
      );
    }).join("");
  }

  function renderMobile() {
    var f = MENU_DATA[activeFacility];
    var day = DAY[activeFacility][activeDate];
    return (
      '<div class="stack">' + dayContent(activeFacility, day, false) + "</div>" +
      (f.post_url ? '<a class="link-row press" href="' + esc(f.post_url) + '" target="_blank" rel="noopener">카카오톡 원본 게시글 보기' + ICON.chevron + "</a>" : "")
    );
  }

  function renderDesktop() {
    return (
      '<div class="cols">' +
        FACILITY_ORDER.map(function (key) {
          var f = MENU_DATA[key];
          return (
            '<section class="col" data-key="' + esc(key) + '">' +
              '<div class="col-head">' +
                '<h2 class="col-title">' + esc(fullName(key)) + "</h2>" +
                (f.post_url ? '<a class="col-link" href="' + esc(f.post_url) + '" target="_blank" rel="noopener" aria-label="' + esc(fullName(key)) + ' 원본 게시글">원본' + ICON.chevronSm + "</a>" : "") +
              "</div>" +
              '<div class="stack">' + dayContent(key, DAY[key][activeDate], true) + "</div>" +
            "</section>"
          );
        }).join("") +
      "</div>"
    );
  }

  function focusSelectorOf(el) {
    if (!el || !el.dataset || !el.dataset.action) return null;
    var s = '[data-action="' + el.dataset.action + '"]';
    if (el.dataset.date && el.dataset.action === "date" && el.closest("#dayStrip")) s = "#dayStrip " + s + '[data-date="' + el.dataset.date + '"]';
    else if (el.dataset.key) s += '[data-key="' + el.dataset.key + '"]';
    else if (el.dataset.action === "date") return null;
    return s;
  }

  function render() {
    var desktop = IS_DESKTOP();
    var content = document.getElementById("content");
    var caption = document.getElementById("caption");
    var headline = document.getElementById("headline");
    var strip = document.getElementById("dayStrip");
    var tabs = document.getElementById("tabs");
    var weekLabel = document.getElementById("weekLabel");
    var prevBtn = document.querySelector('[data-action="prev-week"]');
    var nextBtn = document.querySelector('[data-action="next-week"]');
    var topLink = document.getElementById("topPostLink");

    var focusSel = focusSelectorOf(document.activeElement);

    if (!activeDate) {
      caption.textContent = "";
      headline.textContent = "아직 등록된 식단이 없어요";
      weekLabel.textContent = "";
      strip.innerHTML = "";
      tabs.innerHTML = "";
      prevBtn.disabled = true;
      nextBtn.disabled = true;
      content.innerHTML = noteRow("info", "식단표가 올라오면 이곳에 보여드릴게요");
      return;
    }

    var monday = mondayOf(activeDate);
    var wi = WEEKS.indexOf(monday);
    var slots = weekSlots(monday);
    var mDay = DAY[activeFacility][activeDate];
    var holiday = desktop ? isHolidayAll(activeDate) : !!(mDay && mDay.is_holiday);

    caption.textContent = fmtFull(activeDate) + (desktop ? "" : " · " + shortName(activeFacility));
    headline.textContent = headlineFor(activeDate, holiday);
    weekLabel.textContent = fmtMD(slots[0]) + " – " + fmtMD(slots[slots.length - 1]);
    prevBtn.disabled = wi <= 0;
    nextBtn.disabled = wi === -1 || wi >= WEEKS.length - 1;
    strip.innerHTML = renderDayStrip(slots);
    tabs.innerHTML = renderTabs();

    var postUrl = MENU_DATA[activeFacility].post_url;
    if (postUrl) { topLink.href = postUrl; topLink.hidden = false; } else { topLink.hidden = true; }

    content.innerHTML = desktop ? renderDesktop() : renderMobile();
    if (animateNext) {
      content.classList.remove("fade-in");
      void content.offsetWidth; // 애니메이션 재시작
      content.classList.add("fade-in");
      animateNext = false;
    }

    if (focusSel) {
      var again = document.querySelector(focusSel);
      if (again && !again.disabled) again.focus({ preventScroll: true });
    }
  }

  function moveWeek(step) {
    var wi = WEEKS.indexOf(mondayOf(activeDate));
    var target = WEEKS[wi + step];
    if (!target) return;
    var same = addDays(target, weekdayIdx(activeDate));
    if (DATE_SET[same]) { activeDate = same; return; }
    for (var i = 0; i < ALL_DATES.length; i++) {
      if (mondayOf(ALL_DATES[i]) === target) { activeDate = ALL_DATES[i]; return; }
    }
  }

  function attachEvents() {
    document.addEventListener("click", function (e) {
      var btn = e.target.closest("[data-action]");
      if (!btn || btn.disabled) return;
      var action = btn.dataset.action;
      if (action === "date") {
        if (btn.dataset.date && DATE_SET[btn.dataset.date] && btn.dataset.date !== activeDate) {
          activeDate = btn.dataset.date;
          animateNext = true;
          render();
          if (!btn.closest("#dayStrip")) window.scrollTo({ top: 0, behavior: "smooth" });
        }
      } else if (action === "facility") {
        var key = btn.dataset.key;
        if (MENU_DATA[key] && key !== activeFacility) {
          activeFacility = key;
          saveFacility(key);
          animateNext = true;
          render();
        }
      } else if (action === "prev-week" || action === "next-week") {
        moveWeek(action === "prev-week" ? -1 : 1);
        animateNext = true;
        render();
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initState();
    render();
    attachEvents();
  });
  if (mq.addEventListener) mq.addEventListener("change", render);
  else if (mq.addListener) mq.addListener(render);

  // ---- PWA 홈 화면 추가 바텀시트 ----
  // v4 설치 배너와 같은 조건으로 동작한다:
  //  - 이미 홈 화면 앱으로 열었으면(standalone) 띄우지 않는다.
  //  - 아이폰: 자동 설치가 불가능해 '공유 → 홈 화면에 추가' 안내만 보여준다.
  //  - 안드로이드 등: 브라우저가 beforeinstallprompt를 줄 때만 띄우고, 버튼으로 바로 설치한다.
  //  - 한 번 닫으면 다시 띄우지 않는다(같은 저장 키 gbsa_menu_install_dismissed).
  document.addEventListener("DOMContentLoaded", function () {
    var root = document.getElementById("installSheet");
    var sheet = root.querySelector(".sheet");
    var scrim = root.querySelector(".sheet-scrim");
    var installBtn = document.getElementById("sheetInstall");
    var laterBtn = document.getElementById("sheetLater");
    var iosGuide = document.getElementById("sheetIosGuide");
    var DISMISS_KEY = "gbsa_menu_install_dismissed";
    var SHOW_DELAY = 1200;
    var deferredPrompt = null;
    var isOpen = false;
    var lastFocus = null;
    var closeTimer = null;

    function isDismissed() { try { return !!localStorage.getItem(DISMISS_KEY); } catch (e) { return false; } }
    function remember() { try { localStorage.setItem(DISMISS_KEY, "1"); } catch (e) {} }

    function open(mode) {
      if (isOpen || isDismissed()) return;
      isOpen = true;
      clearTimeout(closeTimer);
      var ios = mode === "ios";
      iosGuide.hidden = !ios;
      installBtn.hidden = ios;
      laterBtn.textContent = ios ? "확인했어요" : "다음에 할게요";
      laterBtn.className = ios ? "btn btn-blue press" : "btn btn-grey press";
      lastFocus = document.activeElement;
      root.hidden = false;
      sheet.style.transform = "";
      scrim.style.opacity = "";
      void root.offsetWidth; // 시작 위치(화면 아래)를 먼저 그린 뒤 올라오게 한다
      root.classList.add("is-open");
      document.documentElement.style.overflow = "hidden";
      // 버튼이 아니라 시트 자체에 초점을 준다(제목부터 읽히고, 터치 화면에 초점 테두리가 생기지 않음)
      setTimeout(function () { sheet.focus({ preventScroll: true }); }, 60);
    }

    function close() {
      if (!isOpen) return;
      isOpen = false;
      remember();
      root.classList.remove("is-open", "is-dragging");
      sheet.style.transform = "";
      scrim.style.opacity = "";
      document.documentElement.style.overflow = "";
      closeTimer = setTimeout(function () { root.hidden = true; }, 520);
      if (lastFocus && lastFocus.focus) lastFocus.focus({ preventScroll: true });
    }

    laterBtn.addEventListener("click", close);
    scrim.addEventListener("click", close);
    installBtn.addEventListener("click", function () {
      if (!deferredPrompt) { close(); return; }
      var p = deferredPrompt;
      deferredPrompt = null;
      p.prompt();
      Promise.resolve(p.userChoice).catch(function () {}).then(close);
    });
    document.addEventListener("keydown", function (e) {
      if (!isOpen) return;
      if (e.key === "Escape") { close(); return; }
      if (e.key === "Tab") { // 시트 안에서만 포커스가 돌게 한다
        var f = Array.prototype.filter.call(sheet.querySelectorAll("button"), function (b) { return !b.hidden; });
        if (!f.length) return;
        var first = f[0], last = f[f.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    });

    // 아래로 끌어내려 닫기 (손을 떼면 속도/거리로 닫을지 판단)
    var drag = null;
    sheet.addEventListener("pointerdown", function (e) {
      if (!isOpen || e.target.closest("button")) return;
      drag = { y: e.clientY, t: performance.now(), dy: 0, v: 0, h: sheet.offsetHeight };
      root.classList.add("is-dragging");
      try { sheet.setPointerCapture(e.pointerId); } catch (err) {}
    });
    sheet.addEventListener("pointermove", function (e) {
      if (!drag) return;
      var now = performance.now();
      var dy = e.clientY - drag.y;
      drag.v = (dy - drag.dy) / Math.max(1, now - drag.t);
      drag.t = now;
      drag.dy = dy;
      var shown = dy > 0 ? dy : dy * 0.15; // 위로 당기면 살짝만 따라온다(고무줄)
      sheet.style.transform = "translate3d(0," + shown + "px,0)";
      scrim.style.opacity = String(Math.max(0, 1 - Math.max(0, dy) / drag.h));
    });
    function endDrag() {
      if (!drag) return;
      var shouldClose = drag.dy > Math.min(120, drag.h * 0.3) || drag.v > 0.5;
      drag = null;
      root.classList.remove("is-dragging");
      if (shouldClose) { close(); }
      else { sheet.style.transform = ""; scrim.style.opacity = ""; }
    }
    sheet.addEventListener("pointerup", endDrag);
    sheet.addEventListener("pointercancel", endDrag);

    if (isDismissed()) return;
    var isIOS = /iphone|ipad|ipod/.test(window.navigator.userAgent.toLowerCase());
    var isStandalone = window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone;
    if (isStandalone) return;
    if (isIOS) {
      setTimeout(function () { open("ios"); }, SHOW_DELAY);
    } else {
      window.addEventListener("beforeinstallprompt", function (e) {
        e.preventDefault();
        deferredPrompt = e;
        setTimeout(function () { open("android"); }, SHOW_DELAY);
      });
    }
  });
})();
</script>
<script>
  // 서비스 워커 등록 — 등록되면 재방문 시 대부분의 요청이 캐시에서 처리되어
  // GitHub Pages 월간 대역폭 소모가 크게 줄어든다. 매주 배포마다 sw.js 내용이
  // 바뀌므로 브라우저가 새 버전을 감지해 캐시를 자동으로 최신 메뉴로 교체한다.
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () {
      // updateViaCache: "none" — sw.js 파일 자체를 브라우저가 HTTP 캐싱하지 않도록 강제.
      navigator.serviceWorker.register("sw.js", { updateViaCache: "none" })
        .then(function (reg) {
          // PWA를 백그라운드에서 열어뒀다가 다시 포그라운드로 돌아올 때마다
          // 서버에 새 sw.js가 있는지 강제로 확인. 브라우저 자체 스케줄(수시간~24시간)에
          // 의존하지 않게 되어, 배포 직후에도 앱을 열면 곧바로 갱신 체크가 일어난다.
          document.addEventListener("visibilitychange", function () {
            if (document.visibilityState === "visible") {
              reg.update().catch(function () {});
            }
          });
        })
        .catch(function (err) {
          console.warn("서비스 워커 등록 실패:", err);
        });

      // 새 서비스 워커가 컨트롤을 넘겨받으면(=활성화되면) 자동으로 새로고침해서
      // 사용자가 수동으로 앱을 껐다 켤 필요 없이 바로 최신 메뉴를 보게 한다.
      var refreshing = false;
      navigator.serviceWorker.addEventListener("controllerchange", function () {
        if (refreshing) return;
        refreshing = true;
        window.location.reload();
      });
    });
  }
</script>
</body>
</html>
"""

MANIFEST_JSON = {
    "name": "광교테크노밸리 구내식당 식단표",
    "short_name": "구내식당 식단표",
    "start_url": ".",
    "display": "standalone",
    "background_color": "#F2F4F6",
    "theme_color": "#FFFFFF",
    "icons": [
        {"src": "icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "icons/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
}


def format_updated_at(now: datetime) -> str:
    """'12월 10일 15:02' 형태 (화면에는 뒤에 ' 업데이트'가 붙는다)."""
    return f"{now.month}월 {now.day}일 {now:%H:%M}"


def build_html(archive: dict) -> str:
    now_str = format_updated_at(datetime.now(KST))
    ordered_names = [n for n in CHANNEL_ORDER if n in archive] + [n for n in archive if n not in CHANNEL_ORDER]

    menu_data = build_menu_data(archive)
    # </script> 같은 문자열이 데이터에 섞여도 스크립트 태그가 끊기지 않게 '<'를 이스케이프한다.
    menu_data_json = json.dumps(menu_data, ensure_ascii=False).replace("<", "\\u003c")
    facility_order_json = json.dumps(ordered_names, ensure_ascii=False)

    html = PAGE_TEMPLATE
    html = html.replace("__UPDATED_AT__", now_str)
    html = html.replace("__BRAND_ICON__", BRAND_ICON_SVG)
    html = html.replace("__FONT_FILE__", FONT_FILE)
    html = html.replace("__FACILITY_ORDER_JSON__", facility_order_json)
    # 메뉴 데이터는 맨 마지막에 넣는다 — 메뉴 이름에 우연히 '__UPDATED_AT__' 같은
    # 자리표시자 글자가 있어도 다시 치환되지 않도록.
    html = html.replace("__MENU_DATA_JSON__", menu_data_json)
    return html


def copy_static_assets():
    icons_src = ASSETS_DIR / "icons"
    icons_dst = SITE_DIR / "icons"
    if icons_src.exists():
        icons_dst.mkdir(parents=True, exist_ok=True)
        for f in list(icons_src.glob("*.png")) + list(icons_src.glob("*.svg")):
            shutil.copy(f, icons_dst / f.name)

    fonts_src = ASSETS_DIR / "fonts"
    fonts_dst = SITE_DIR / "fonts"
    if fonts_src.exists():
        fonts_dst.mkdir(parents=True, exist_ok=True)
        for f in fonts_src.iterdir():
            if f.is_file():
                shutil.copy(f, fonts_dst / f.name)
    if not (fonts_dst / FONT_FILE).exists():
        print(f"경고: assets/fonts/{FONT_FILE}가 없습니다. 기기 기본 글꼴로 표시됩니다.")

    css_src = ASSETS_DIR / "styles.css"
    if css_src.exists():
        SITE_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy(css_src, SITE_DIR / "styles.css")
    else:
        print("경고: assets/styles.css가 없습니다. tailwind 폴더에서 npm run build로 먼저 빌드하세요.")

    (SITE_DIR / "manifest.json").write_text(
        json.dumps(MANIFEST_JSON, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def write_service_worker(version: str):
    """sw.js를 SITE_DIR에 생성한다. version이 바뀌면(=매주 배포) 브라우저가
    새 서비스 워커로 교체하면서 이전 주 캐시를 자동으로 지운다."""
    # 미리 받아둘 파일이 하나라도 없으면 서비스 워커 설치(precache)가 통째로 실패한다.
    # 실제로 만들어진 파일만 목록에 넣어 그런 일이 없게 한다.
    precache = [u for u in SW_PRECACHE_URLS if u == "./" or (SITE_DIR / u).exists()]
    missing = sorted(set(SW_PRECACHE_URLS) - set(precache))
    if missing:
        print(f"경고: 서비스 워커 사전 캐시에서 빠진 파일: {missing}")
    sw = SW_TEMPLATE
    sw = sw.replace("__SW_CACHE_VERSION__", version)
    sw = sw.replace("__SW_PRECACHE_URLS_JSON__", json.dumps(precache, ensure_ascii=False))
    (SITE_DIR / "sw.js").write_text(sw, encoding="utf-8")


def main():
    if not ARCHIVE_PATH.exists():
        print("data/archive.json이 없습니다. merge_archive.py를 먼저 실행하세요.")
        return

    archive = json.loads(ARCHIVE_PATH.read_text(encoding="utf-8"))
    html = build_html(archive)
    # 배포 시각을 캐시 버전으로 사용 — 매주 재배포 때마다 값이 바뀌어
    # 서비스 워커가 이전 캐시를 자동으로 교체하게 만든다.
    sw_version = datetime.now(KST).strftime("%Y%m%d%H%M%S")

    SITE_DIR.mkdir(parents=True, exist_ok=True)
    (SITE_DIR / "index.html").write_text(html, encoding="utf-8")
    copy_static_assets()
    write_service_worker(sw_version)
    print(f"사이트 생성 완료: {SITE_DIR / 'index.html'}")
    print(f"서비스 워커 캐시 버전: {sw_version}")


if __name__ == "__main__":
    main()
