// 豆瓣片单（TVBox JS Spider）——使用 m.douban.com 移动端 rexxar 接口，避开 frodo 997 反爬。
// 仅提供发现/详情元数据；点击影片后由 TVBox 自动跨站搜索片源（空播放列表触发换源）。

var API = "https://m.douban.com/rexxar/api/v2/";
var UA = "Mozilla/5.0 (Linux; Android 13; MI 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36";
var REF = "https://m.douban.com/";
var PAGE_SIZE = 20;

var CLASSES = [
    { type_id: "home", type_name: "主页" },
    { type_id: "movie", type_name: "热门电影" },
    { type_id: "showing", type_name: "正在热映" },
    { type_id: "tv", type_name: "热播剧集" },
    { type_id: "domestic", type_name: "国产剧集" },
    { type_id: "variety", type_name: "热门综艺" },
    { type_id: "anime", type_name: "热门动漫" }
];

var FEEDS = {
    movie: "subject_collection/movie_hot_gaia/items",
    showing: "subject_collection/movie_showing/items",
    tv: "subject_collection/tv_hot/items",
    domestic: "subject_collection/tv_domestic/items",
    variety: "subject_collection/tv_variety_show/items",
    anime: "subject_collection/tv_animation/items"
};

var homeListCache = null;
var homeListCacheAt = 0;

function apiGet(path) {
    try {
        var res = req(API + path, {
            async: false,
            headers: {
                "User-Agent": UA,
                "Referer": REF,
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "zh-CN,zh;q=0.9"
            },
            timeout: 15000
        });
        if (!res || !res.content) return null;
        var content = res.content;
        if (typeof content !== "string") content = String(content);
        if (content.charAt(0) !== "{") return null;
        return JSON.parse(content);
    } catch (e) {
        return null;
    }
}

function imgUrl(url) {
    if (!url) return "";
    if (url.indexOf("@Referer=") >= 0) return url;
    return url + "@Referer=" + REF;
}

function parseUri(uri) {
    if (!uri) return null;
    var m = /(?:movie|tv)\/(\d+)/.exec(uri);
    if (!m) return null;
    var t = /\/tv\//.exec(uri) ? "tv" : "movie";
    return { type: t, id: m[1] };
}

function ratingValue(obj) {
    if (!obj || !obj.rating) return 0;
    var v = obj.rating.value;
    if (typeof v === "number" && v > 0) return v;
    return 0;
}

function makeRemarks(obj, type) {
    var parts = [];
    var r = ratingValue(obj);
    if (r > 0) parts.push("豆瓣" + r.toFixed(1));
    if (obj.episodes_info) parts.push(String(obj.episodes_info));
    else if (obj.year && parts.length === 0) parts.push(String(obj.year));
    return parts.join(" · ");
}

function normalizeItem(it) {
    if (!it || typeof it !== "object") return null;
    var type = it.type || "";
    var id = it.id ? String(it.id) : "";
    if (!id || (type !== "movie" && type !== "tv")) {
        var p = parseUri(it.uri);
        if (p) {
            if (!id) id = p.id;
            if (type !== "movie" && type !== "tv") type = p.type;
        }
    }
    if (!id || (type !== "movie" && type !== "tv")) return null;
    var title = it.title || it.name || "";
    if (!title) return null;
    var pic = "";
    if (it.pic) pic = it.pic.large || it.pic.normal || "";
    if (!pic && it.cover) pic = it.cover.url || "";
    if (!pic) pic = it.cover_url || "";
    var note = makeRemarks(it, type);
    if (!note && it.card_subtitle) {
        var seg = String(it.card_subtitle).split(" / ");
        if (seg.length > 0 && seg[0]) note = seg[0];
    }
    if (!note && it.release_date) note = String(it.release_date);
    return {
        vod_id: type + ":" + id,
        vod_name: String(title),
        vod_pic: imgUrl(pic),
        vod_remarks: note,
        type_name: type === "tv" ? "剧集" : "电影"
    };
}

function normalizeList(items) {
    var out = [];
    var seen = {};
    if (!items) return out;
    for (var i = 0; i < items.length; i++) {
        var v = normalizeItem(items[i]);
        if (!v || seen[v.vod_id]) continue;
        seen[v.vod_id] = 1;
        out.push(v);
    }
    return out;
}

function collection(id, start, count) {
    var path = FEEDS[id];
    if (!path) return null;
    return apiGet(path + "?start=" + start + "&count=" + count);
}

function buildHomeList() {
    var now = Date.now();
    if (homeListCache && now - homeListCacheAt < 120000) return homeListCache;
    var groups = [
        { id: "movie", count: 12 },
        { id: "tv", count: 10 },
        { id: "anime", count: 6 }
    ];
    var lists = [];
    for (var i = 0; i < groups.length; i++) {
        var d = collection(groups[i].id, 0, groups[i].count);
        var arr = d && d.subject_collection_items ? normalizeList(d.subject_collection_items) : [];
        lists.push(arr);
    }
    var mixed = [];
    var seen = {};
    var maxLen = 0;
    for (var j = 0; j < lists.length; j++) if (lists[j].length > maxLen) maxLen = lists[j].length;
    for (var row = 0; row < maxLen; row++) {
        for (var k = 0; k < lists.length; k++) {
            if (row >= lists[k].length) continue;
            var v = lists[k][row];
            if (seen[v.vod_id]) continue;
            seen[v.vod_id] = 1;
            mixed.push(v);
        }
    }
    homeListCache = mixed;
    homeListCacheAt = now;
    return mixed;
}

function init(ext) {
    // 无状态，无需初始化
}

function home(filter) {
    var list = buildHomeList();
    return JSON.stringify({
        "class": CLASSES,
        "filters": {},
        "list": list
    });
}

function homeVod() {
    return JSON.stringify({ "list": buildHomeList() });
}

function category(tid, pg, filter, extend) {
    var page = parseInt(pg || "1", 10);
    if (!(page > 0)) page = 1;
    if (tid === "home") {
        var homeList = buildHomeList();
        return JSON.stringify({
            "page": 1,
            "pagecount": 1,
            "limit": homeList.length,
            "total": homeList.length,
            "list": homeList
        });
    }
    if (!FEEDS[tid]) {
        return JSON.stringify({ "page": 1, "pagecount": 1, "limit": 0, "total": 0, "list": [] });
    }
    var start = (page - 1) * PAGE_SIZE;
    var data = collection(tid, start, PAGE_SIZE);
    var raw = data && data.subject_collection_items ? data.subject_collection_items : [];
    var list = normalizeList(raw);
    var total = data && typeof data.total === "number" ? data.total : list.length;
    var pagecount = Math.ceil(total / PAGE_SIZE);
    if (pagecount < 1) pagecount = 1;
    return JSON.stringify({
        "page": page,
        "pagecount": pagecount,
        "limit": PAGE_SIZE,
        "total": total,
        "list": list
    });
}

function joinNames(arr, limit) {
    if (!arr || !arr.length) return "";
    var out = [];
    for (var i = 0; i < arr.length && out.length < limit; i++) {
        if (arr[i] && arr[i].name) out.push(String(arr[i].name));
    }
    return out.join(" / ");
}

function detail(id) {
    var kind = "";
    var sid = String(id || "");
    var m = /^(movie|tv):(\d+)$/.exec(sid);
    if (m) {
        kind = m[1];
        sid = m[2];
    } else {
        var p = /(\d+)/.exec(sid);
        if (!p) return JSON.stringify({ "list": [] });
        sid = p[1];
        var probe = apiGet("movie/" + sid + "?for_mobile=1");
        if (probe && probe.title) {
            kind = "movie";
        } else {
            probe = apiGet("tv/" + sid + "?for_mobile=1");
            if (probe && probe.title) kind = "tv";
        }
        if (!kind) return JSON.stringify({ "list": [] });
        return buildDetail(probe, kind, sid);
    }
    var d = apiGet(kind + "/" + sid + "?for_mobile=1");
    if (!d || !d.title) return JSON.stringify({ "list": [] });
    return buildDetail(d, kind, sid);
}

function buildDetail(d, kind, sid) {
    var pic = "";
    if (d.pic) pic = d.pic.large || d.pic.normal || "";
    if (!pic) pic = d.cover_url || "";
    var rating = 0;
    var ratingCount = 0;
    if (d.rating) {
        if (typeof d.rating.value === "number") rating = d.rating.value;
        if (typeof d.rating.count === "number") ratingCount = d.rating.count;
    }
    var content = "";
    if (rating > 0) {
        content += "豆瓣评分 " + rating.toFixed(1);
        if (ratingCount > 0) content += "（" + ratingCount + "人评价）";
        content += "\n";
    }
    if (d.intro) content += String(d.intro);
    if (d.url) content += "\n\n豆瓣页面：" + String(d.url);
    var year = d.year ? String(d.year) : "";
    if (!year && d.release_date) year = String(d.release_date);
    var y = parseInt(year, 10);
    var video = {
        vod_id: kind + ":" + sid,
        vod_name: String(d.title),
        vod_pic: imgUrl(pic),
        type_name: kind === "tv" ? "剧集" : "电影",
        vod_year: isNaN(y) ? "" : String(y),
        vod_area: (d.countries && d.countries.join(" / ")) || "",
        vod_lang: (d.languages && d.languages.join(" / ")) || "",
        vod_actor: joinNames(d.actors, 15),
        vod_director: joinNames(d.directors, 5),
        vod_class: (d.genres && d.genres.join(",")) || "",
        vod_content: content,
        vod_remarks: rating > 0 ? ("豆瓣" + rating.toFixed(1)) : (d.episodes_info || ""),
        vod_play_from: "",
        vod_play_url: ""
    };
    return JSON.stringify({ "list": [video] });
}

function parseSearchSubjects(data, out, seen, quick) {
    var subjects = data && data.subjects && data.subjects.items ? data.subjects.items : [];
    for (var i = 0; i < subjects.length; i++) {
        var item = subjects[i] && subjects[i].target ? subjects[i].target : null;
        if (!item) continue;
        var ttype = item.target_type || "";
        var uri = item.uri || "";
        if (!ttype || (ttype !== "movie" && ttype !== "tv")) {
            var pu = parseUri(uri);
            if (!pu) continue;
            ttype = pu.type;
        }
        var id = item.id ? String(item.id) : "";
        if (!id) continue;
        var vk = ttype + ":" + id;
        if (seen[vk]) continue;
        seen[vk] = 1;
        var pic = item.cover_url || (item.pic && (item.pic.large || item.pic.normal)) || "";
        var note = "";
        if (item.rating && typeof item.rating.value === "number" && item.rating.value > 0) {
            note = "豆瓣" + item.rating.value.toFixed(1);
        } else if (item.year) {
            note = String(item.year);
        }
        out.push({
            vod_id: vk,
            vod_name: String(item.title || ""),
            vod_pic: imgUrl(pic),
            vod_remarks: note,
            type_name: ttype === "tv" ? "剧集" : "电影"
        });
        if (quick && out.length >= 8) break;
    }
}

function search(key, quick, pg) {
    var q = String(key || "").trim();
    if (!q) return JSON.stringify({ "list": [] });
    var out = [];
    var seen = {};
    parseSearchSubjects(apiGet("search?q=" + encodeURIComponent(q) + "&type=movie"), out, seen, quick);
    // 豆瓣移动搜索对整串中文有时只命中图书，按字加空格可得到剧集/电影条目。
    if (out.length === 0 && !/\s/.test(q) && q.length >= 3) {
        var spaced = q.split("").join(" ");
        parseSearchSubjects(apiGet("search?q=" + encodeURIComponent(spaced) + "&type=movie"), out, seen, quick);
    }
    return JSON.stringify({ "list": out });
}

function play(flag, id, vipFlags) {
    return JSON.stringify({ "parse": 0, "playUrl": "", "url": "" });
}

function action(action) {
    return "";
}

export function __jsEvalReturn() {
    return {
        init: init,
        home: home,
        homeVod: homeVod,
        category: category,
        detail: detail,
        search: search,
        play: play,
        action: action
    };
}
