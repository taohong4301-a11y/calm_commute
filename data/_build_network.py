# -*- coding: utf-8 -*-
"""Generates data/network.json: a real central-Tokyo subway graph.

Station order and station codes follow the operators' published line order.
Hop times and transfer times are MODELLED defaults; when ODPT_KEY is set the
ODPT client replaces them with real timetable times. The JSON shape here is
exactly what the ODPT client emits, so live data drops straight in.
"""
import json
import io

L = {}


# ODPT licence tier per operator, audited from the ODPT CKAN catalogue 2026-12-10.
#   "basic"     = 公共交通オープンデータ基本ライセンス - granted on ordinary registration
#   "ccby"      = CC BY 4.0 - most permissive
#   "challenge" = 公共交通オープンデータチャレンジ限定ライセンス - NOT granted on ordinary
#                 registration; restricted to Open Data Challenge participants.
# Lines marked "challenge" are excluded from routing by default (see planner).
LICENCE = {
    "odpt.Railway:TokyoMetro.": "basic",
    "odpt.Railway:Toei.": "ccby",
    "odpt.Railway:JR-East.": "challenge",
}


def licence_for(rid):
    for prefix, tier in LICENCE.items():
        if rid.startswith(prefix):
            return tier
    return "unknown"


def line(rid, en, ja, code, colour, stations, hop=115, cars=10):
    L[rid] = dict(
        id=rid, name_en=en, name_ja=ja, code=code, colour=colour,
        cars=cars, hop_seconds=hop, licence=licence_for(rid),
        stations=[
            dict(index=i + 1, code="%s%02d" % (code, i + 1), name_en=a, name_ja=b)
            for i, (a, b) in enumerate(stations)
        ],
    )


line("odpt.Railway:TokyoMetro.Marunouchi", "Marunouchi", "丸ノ内線", "M", "#F62E36", [
    ("Ogikubo", "荻窪"), ("Minami-asagaya", "南阿佐ケ谷"), ("Shin-koenji", "新高円寺"),
    ("Higashi-koenji", "東高円寺"), ("Shin-nakano", "新中野"), ("Nakano-sakaue", "中野坂上"),
    ("Nishi-shinjuku", "西新宿"), ("Shinjuku", "新宿"), ("Shinjuku-sanchome", "新宿三丁目"),
    ("Shinjuku-gyoemmae", "新宿御苑前"), ("Yotsuya-sanchome", "四谷三丁目"), ("Yotsuya", "四ツ谷"),
    ("Akasaka-mitsuke", "赤坂見附"), ("Kokkai-gijidomae", "国会議事堂前"), ("Kasumigaseki", "霞ケ関"),
    ("Ginza", "銀座"), ("Tokyo", "東京"), ("Otemachi", "大手町"), ("Awajicho", "淡路町"),
    ("Ochanomizu", "御茶ノ水"), ("Hongo-sanchome", "本郷三丁目"), ("Korakuen", "後楽園"),
    ("Myogadani", "茗荷谷"), ("Shin-otsuka", "新大塚"), ("Ikebukuro", "池袋"),
], hop=112, cars=6)

line("odpt.Railway:TokyoMetro.Tozai", "Tozai", "東西線", "T", "#009BBF", [
    ("Nakano", "中野"), ("Ochiai", "落合"), ("Takadanobaba", "高田馬場"), ("Waseda", "早稲田"),
    ("Kagurazaka", "神楽坂"), ("Iidabashi", "飯田橋"), ("Kudanshita", "九段下"),
    ("Takebashi", "竹橋"), ("Otemachi", "大手町"), ("Nihombashi", "日本橋"),
    ("Kayabacho", "茅場町"), ("Monzen-nakacho", "門前仲町"), ("Kiba", "木場"),
    ("Toyocho", "東陽町"), ("Minami-sunamachi", "南砂町"), ("Nishi-kasai", "西葛西"),
    ("Kasai", "葛西"), ("Urayasu", "浦安"), ("Minami-gyotoku", "南行徳"), ("Gyotoku", "行徳"),
    ("Myoden", "妙典"), ("Baraki-nakayama", "原木中山"), ("Nishi-funabashi", "西船橋"),
], hop=118, cars=10)

line("odpt.Railway:TokyoMetro.Chiyoda", "Chiyoda", "千代田線", "C", "#00BB85", [
    ("Yoyogi-uehara", "代々木上原"), ("Yoyogi-koen", "代々木公園"), ("Meiji-jingumae", "明治神宮前"),
    ("Omote-sando", "表参道"), ("Nogizaka", "乃木坂"), ("Akasaka", "赤坂"),
    ("Kokkai-gijidomae", "国会議事堂前"), ("Kasumigaseki", "霞ケ関"), ("Hibiya", "日比谷"),
    ("Otemachi", "大手町"), ("Shin-ochanomizu", "新御茶ノ水"), ("Yushima", "湯島"),
    ("Nezu", "根津"), ("Sendagi", "千駄木"), ("Nishi-nippori", "西日暮里"), ("Machiya", "町屋"),
    ("Kita-senju", "北千住"), ("Ayase", "綾瀬"),
], hop=116, cars=10)

line("odpt.Railway:TokyoMetro.Hanzomon", "Hanzomon", "半蔵門線", "Z", "#8F76D6", [
    ("Shibuya", "渋谷"), ("Omote-sando", "表参道"), ("Aoyama-itchome", "青山一丁目"),
    ("Nagatacho", "永田町"), ("Hanzomon", "半蔵門"), ("Kudanshita", "九段下"),
    ("Jimbocho", "神保町"), ("Otemachi", "大手町"), ("Mitsukoshimae", "三越前"),
    ("Suitengumae", "水天宮前"), ("Kiyosumi-shirakawa", "清澄白河"), ("Sumiyoshi", "住吉"),
    ("Kinshicho", "錦糸町"), ("Oshiage", "押上"),
], hop=118, cars=10)

line("odpt.Railway:TokyoMetro.Yurakucho", "Yurakucho", "有楽町線", "Y", "#C1A470", [
    ("Wakoshi", "和光市"), ("Chikatetsu-narimasu", "地下鉄成増"), ("Chikatetsu-akatsuka", "地下鉄赤塚"),
    ("Heiwadai", "平和台"), ("Hikawadai", "氷川台"), ("Kotake-mukaihara", "小竹向原"),
    ("Senkawa", "千川"), ("Kanamecho", "要町"), ("Ikebukuro", "池袋"),
    ("Higashi-ikebukuro", "東池袋"), ("Gokokuji", "護国寺"), ("Edogawabashi", "江戸川橋"),
    ("Iidabashi", "飯田橋"), ("Ichigaya", "市ケ谷"), ("Kojimachi", "麹町"),
    ("Nagatacho", "永田町"), ("Sakuradamon", "桜田門"), ("Yurakucho", "有楽町"),
    ("Ginza-itchome", "銀座一丁目"), ("Shintomicho", "新富町"), ("Tsukishima", "月島"),
    ("Toyosu", "豊洲"), ("Tatsumi", "辰巳"), ("Shin-kiba", "新木場"),
], hop=116, cars=10)

line("odpt.Railway:Toei.Shinjuku", "Toei Shinjuku", "都営新宿線", "S", "#B0BF1A", [
    ("Shinjuku", "新宿"), ("Shinjuku-sanchome", "新宿三丁目"), ("Akebonobashi", "曙橋"),
    ("Ichigaya", "市ケ谷"), ("Kudanshita", "九段下"), ("Jimbocho", "神保町"),
    ("Ogawamachi", "小川町"), ("Iwamotocho", "岩本町"), ("Morishita", "森下"),
    ("Kikukawa", "菊川"), ("Sumiyoshi", "住吉"), ("Nishi-ojima", "西大島"), ("Ojima", "大島"),
    ("Higashi-ojima", "東大島"), ("Funabori", "船堀"), ("Ichinoe", "一之江"), ("Mizue", "瑞江"),
    ("Shinozaki", "篠崎"), ("Motoyawata", "本八幡"),
], hop=120, cars=10)

line("odpt.Railway:Toei.Mita", "Toei Mita", "都営三田線", "I", "#0079C2", [
    ("Meguro", "目黒"), ("Shirokanedai", "白金台"), ("Shirokane-takanawa", "白金高輪"),
    ("Mita", "三田"), ("Shibakoen", "芝公園"), ("Onarimon", "御成門"),
    ("Uchisaiwaicho", "内幸町"), ("Hibiya", "日比谷"), ("Otemachi", "大手町"),
    ("Jimbocho", "神保町"), ("Suidobashi", "水道橋"), ("Kasuga", "春日"), ("Hakusan", "白山"),
    ("Sengoku", "千石"), ("Sugamo", "巣鴨"), ("Nishi-sugamo", "西巣鴨"),
    ("Shin-itabashi", "新板橋"), ("Itabashi-kuyakushomae", "板橋区役所前"),
    ("Itabashihoncho", "板橋本町"), ("Motohasunuma", "本蓮沼"), ("Shimura-sakaue", "志村坂上"),
    ("Shimura-sanchome", "志村三丁目"), ("Hasune", "蓮根"), ("Nishidai", "西台"),
    ("Takashimadaira", "高島平"), ("Shin-takashimadaira", "新高島平"),
    ("Nishi-takashimadaira", "西高島平"),
], hop=116, cars=6)

line("odpt.Railway:JR-East.ChuoRapid", "Chuo Rapid", "中央線快速", "JC", "#F15A22", [
    ("Shinjuku", "新宿"), ("Yotsuya", "四ツ谷"), ("Ochanomizu", "御茶ノ水"),
    ("Kanda", "神田"), ("Tokyo", "東京"),
], hop=200, cars=10)


# ---------------------------------------------------------------- transfers
# Same-name stations connect. Default 4 min / moderate corridor load, with
# overrides for interchanges known to be long or loud.
OVERRIDE = {
    ("Otemachi", "odpt.Railway:Toei.Mita", "odpt.Railway:TokyoMetro.Marunouchi"):
        (8, 0.75, "Long underground corridor across the Otemachi concourse"),
    ("Otemachi", "odpt.Railway:Toei.Mita", "odpt.Railway:TokyoMetro.Tozai"):
        (7, 0.70, "Long corridor"),
    ("Otemachi", "odpt.Railway:TokyoMetro.Marunouchi", "odpt.Railway:TokyoMetro.Chiyoda"):
        (5, 0.55, ""),
    ("Otemachi", "odpt.Railway:TokyoMetro.Tozai", "odpt.Railway:TokyoMetro.Marunouchi"):
        (4, 0.50, ""),
    ("Shinjuku", "odpt.Railway:TokyoMetro.Marunouchi", "odpt.Railway:Toei.Shinjuku"):
        (7, 0.85, "Crosses the Shinjuku central concourse: very busy and loud 08:00-09:30"),
    ("Shinjuku", "odpt.Railway:TokyoMetro.Marunouchi", "odpt.Railway:JR-East.ChuoRapid"):
        (8, 0.90, "Shinjuku JR concourse: the loudest interchange in the network"),
    ("Shinjuku", "odpt.Railway:Toei.Shinjuku", "odpt.Railway:JR-East.ChuoRapid"):
        (8, 0.88, "Shinjuku JR concourse"),
    ("Kudanshita", "odpt.Railway:Toei.Shinjuku", "odpt.Railway:TokyoMetro.Tozai"):
        (3, 0.35, "Short level change"),
    ("Kudanshita", "odpt.Railway:TokyoMetro.Hanzomon", "odpt.Railway:TokyoMetro.Tozai"):
        (2, 0.25, "Cross-platform"),
    ("Iidabashi", "odpt.Railway:TokyoMetro.Tozai", "odpt.Railway:TokyoMetro.Yurakucho"):
        (6, 0.55, "Long passage"),
    ("Jimbocho", "odpt.Railway:Toei.Shinjuku", "odpt.Railway:TokyoMetro.Hanzomon"):
        (3, 0.30, ""),
    ("Nagatacho", "odpt.Railway:TokyoMetro.Yurakucho", "odpt.Railway:TokyoMetro.Hanzomon"):
        (4, 0.40, ""),
    ("Tokyo", "odpt.Railway:TokyoMetro.Marunouchi", "odpt.Railway:JR-East.ChuoRapid"):
        (7, 0.80, "Tokyo station concourse, busy"),
}

by_name = {}
for rid, ln in L.items():
    for st in ln["stations"]:
        by_name.setdefault(st["name_en"], []).append((rid, st["code"], st["name_ja"]))

transfers = []
for name, lst in sorted(by_name.items()):
    if len(lst) < 2:
        continue
    for i in range(len(lst)):
        for j in range(i + 1, len(lst)):
            a, b = lst[i], lst[j]
            hit = OVERRIDE.get((name, a[0], b[0])) or OVERRIDE.get((name, b[0], a[0]))
            mins, load, note = hit if hit else (4, 0.45, "")
            transfers.append(dict(
                station_en=name, station_ja=a[2],
                from_line=a[0], to_line=b[0],
                minutes=mins, corridor_load=load, note=note,
            ))

net = dict(
    _meta=dict(
        what="Central Tokyo subway graph: published station order and codes; modelled hop and transfer times.",
        station_order_source="Operator published line orders (Tokyo Metro, Toei, JR East)",
        hop_times="MODELLED per-line defaults. Replaced by real odpt:StationTimetable times when ODPT_KEY is set.",
        transfer_times="MODELLED, with overrides for known long or loud interchanges.",
        built="2026-12-10", lines=len(L), transfers=len(transfers),
        licence_audit={
            "audited": "2026-12-10 against https://ckan.odpt.org",
            "basic_on_registration": "All 10 Tokyo Metro datasets (railway, station, station timetable, train timetable, train status/delays, passenger survey, GTFS-RT alerts) are 公共交通オープンデータ基本ライセンス.",
            "ccby": "All Toei (東京都交通局) rail datasets are CC BY 4.0, including 列車ロケーション情報 (live train positions).",
            "challenge_only": "JR East and Keio realtime feeds are 公共交通オープンデータチャレンジ限定ライセンス and are NOT available on ordinary registration. JR lines here are excluded from routing unless ODPT_ALLOW_CHALLENGE=1.",
            "conclusion": "Tokyo Metro + Toei alone cover the full Calm Commute feature set at the lowest permission tier.",
        },
    ),
    lines=L,
    transfers=transfers,
)

with io.open("data/network.json", "w", encoding="utf-8") as f:
    json.dump(net, f, ensure_ascii=False, indent=1)

print("lines:", len(L),
      "stations:", sum(len(v["stations"]) for v in L.values()),
      "transfers:", len(transfers),
      "interchanges:", sum(1 for n, l in by_name.items() if len(l) > 1))
