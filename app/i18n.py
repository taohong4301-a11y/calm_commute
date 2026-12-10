# -*- coding: utf-8 -*-
"""Server-side strings for the plan text (EN / JA).

The UI chrome is translated in the front end; this covers the sentences the
planner generates, which are the ones that actually carry the advice. Plain
language in both: short sentences, no jargon, no alarm.
"""
from typing import Any, Dict

S: Dict[str, Dict[str, Any]] = {
    "en": {
        "tag.calmest": "CALMEST",
        "tag.balanced": "BALANCED",
        "tag.fastest": "FASTEST",
        "tag.alt_route": "ANOTHER ROUTE",
        "tag.alt_time": "ANOTHER TIME",

        "note.calmest.big": "Leave {min} min earlier than the latest option and the sensory load drops to about {pct}% of it.",
        "note.calmest.small": "Leave {min} min earlier than the latest option, for a modest drop in load.",
        "note.calmest.plain": "The calmest departure in your window.",
        "note.fastest.cost": "The latest you can leave and still arrive on time. Costs you about {pts} points more sensory load than the calmest option.",
        "note.fastest.plain": "The latest you can leave and still arrive on time.",
        "note.balanced": "A middle option: a sensible buffer without the worst of the crowd.",
        "note.alt_route": "A different way round, via {lines}.",
        "note.alt_route.direct": "No transfers.",
        "note.alt_route.worse": "Calmer options exist, but this one may suit if you know the route.",
        "note.alt_route.similar": "About as calm, and worth knowing as a backup if your line is disrupted.",
        "note.alt_time": "Another departure that works, if the first one does not suit you.",

        "lead.no_tradeoff": "In your window there is no trade-off to make: the latest train you can take is also the calmest, because the peak is over by then. Here it is, with other routes for comparison.",

        "detail.from": "{line} Line from {station}",
        "detail.car": "car {car}",
        "detail.seat": "seat chance ~{pct}%",
        "detail.no_transfers": "no transfers",
        "detail.transfers": "{n} transfer",
        "detail.transfers.plural": "{n} transfers",

        "tl.leave_home": "Leave home",
        "tl.leave_home.note": "Allow {min} min to the station. Back streets are usually quieter than the main road.",
        "tl.station": "{station} station",
        "tl.station.note": "Head for a side gate if you can: the central concourse is busiest and loudest in the morning peak.",
        "tl.ride": "{line} Line, car {car}",
        "tl.ride.note": "{a} → {b}, {stops} {stopword}, about {min} min. Seat chance roughly {seat}%. Crowding {band}.",
        "tl.change": "Change at {station}",
        "tl.change.note": "Change at {station}, about {min} min.",
        "tl.arrive": "{station}, arrive",
        "tl.arrive.note": "Use a quieter exit where there is one, and give yourself a moment before you go on.",
        "tl.errand.note": "Quietest around this time (busyness {busy}/100). {extra}",
        "tl.errand.unknown": "I do not have busyness data for this yet, so I cannot say when it is quietest.",

        "band.low": "low", "band.medium": "medium", "band.high": "high",
        "stop": "stop", "stops": "stops",

        "err.no_route": "I could not find a route from {a} to {b} on the lines I have. Try a station on the Tokyo Metro or Toei network.",
        "err.tight": "Nothing on these lines arrives by {time} with a little buffer. The quickest route takes about {min} minutes.",
        "err.no_service": "Trains are not running then. The subway runs roughly 05:00 to 00:30, and your deadline of {time} falls outside that.",
    },
    "ja": {
        "tag.calmest": "一番静か",
        "tag.balanced": "バランス",
        "tag.fastest": "ぎりぎり",
        "tag.alt_route": "別ルート",
        "tag.alt_time": "別の時刻",

        "note.calmest.big": "一番遅い案より{min}分早く出ると、感覚負荷はおよそ{pct}%まで下がります。",
        "note.calmest.small": "一番遅い案より{min}分早く出ると、負荷が少し下がります。",
        "note.calmest.plain": "この時間帯で一番静かな出発です。",
        "note.fastest.cost": "時間内に着ける一番遅い出発です。一番静かな案より感覚負荷が約{pts}ポイント高くなります。",
        "note.fastest.plain": "時間内に着ける一番遅い出発です。",
        "note.balanced": "中間の案です。余裕をもちつつ、混雑のピークは避けられます。",
        "note.alt_route": "{lines}を使う別の行き方です。",
        "note.alt_route.direct": "乗り換えなし。",
        "note.alt_route.worse": "もっと静かな案もありますが、慣れた道ならこちらも選べます。",
        "note.alt_route.similar": "静かさはほぼ同じです。運転見合わせのときの代替として覚えておくと安心です。",
        "note.alt_time": "最初の案が合わないときの、別の出発時刻です。",

        "lead.no_tradeoff": "この時間帯では迷う必要がありません。時間内に間に合う一番遅い電車が、同時に一番静かです。ピークが過ぎているためです。参考として別ルートも並べます。",

        "detail.from": "{station}から{line}",
        "detail.car": "{car}号車",
        "detail.seat": "座れる可能性 約{pct}%",
        "detail.no_transfers": "乗り換えなし",
        "detail.transfers": "乗り換え{n}回",
        "detail.transfers.plural": "乗り換え{n}回",

        "tl.leave_home": "家を出る",
        "tl.leave_home.note": "駅まで{min}分みてください。大通りより裏道のほうが静かなことが多いです。",
        "tl.station": "{station}駅",
        "tl.station.note": "可能なら端の改札へ。中央コンコースは朝のピークに最も混み、音も大きくなります。",
        "tl.ride": "{line} {car}号車",
        "tl.ride.note": "{a}→{b}、{stops}駅、約{min}分。座れる可能性は約{seat}%。混雑は{band}。",
        "tl.change": "{station}で乗り換え",
        "tl.change.note": "{station}で乗り換え、約{min}分。",
        "tl.arrive": "{station} 到着",
        "tl.arrive.note": "静かな出口があればそちらへ。少し間をおいてから次に向かってください。",
        "tl.errand.note": "この時間帯が一番空いています（混み具合 {busy}/100）。{extra}",
        "tl.errand.unknown": "この場所の混み具合データがまだないため、空いている時間はお伝えできません。",

        "band.low": "低", "band.medium": "中", "band.high": "高",
        "stop": "駅", "stops": "駅",

        "err.no_route": "手持ちの路線では{a}から{b}への経路が見つかりませんでした。東京メトロ・都営地下鉄の駅でお試しください。",
        "err.tight": "この路線で{time}までに余裕をもって着く便がありません。最短でも約{min}分かかります。",
        "err.no_service": "その時間は電車が動いていません。地下鉄はおおむね5:00〜0:30の運行で、ご指定の{time}は運行時間外です。",
    },
}


def t(lang: str, key: str, **kw) -> str:
    table = S.get(lang) or S["en"]
    s = table.get(key)
    if s is None:
        s = S["en"].get(key, key)
    try:
        return s.format(**kw)
    except (KeyError, IndexError):
        return s


def sep(lang: str) -> str:
    return " · "
