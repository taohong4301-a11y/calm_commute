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

        "change.later": "depart about {min} min later",
        "change.earlier": "depart about {min} min earlier",
        "change.no_transfers": "no transfers",
        "change.noise": "more weight on noise",
        "change.crowd": "more weight on crowding",
        "change.seat": "more weight on getting a seat",
        "change.calmer": "prefer calmer, accept more time",
        "change.faster": "prefer quicker, accept more load",
        "change.another": "a different route",
        "reply.no_later": "That is already the last departure that still gets you there in time, so I have kept it.",
        "reply.no_earlier": "I cannot go earlier than that and still have trains running, so I have kept it.",
        "reply.no_direct": "There is no route without a transfer between these two, so I have kept the best one with a change.",
        "reply.applied": "Done: {changes}.",
        "reply.already": "That is already the case for this plan, so nothing changed.",
        "reply.nothing": "I have kept the plan as it was.",
        "band.low": "low", "band.medium": "medium", "band.high": "high",
        "stop": "stop", "stops": "stops",

        "err.no_destination": "Tell me where you need to get to, for example \"Otemachi by 10:00\".",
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

        "change.later": "出発を約{min}分遅く",
        "change.earlier": "出発を約{min}分早く",
        "change.no_transfers": "乗り換えなし",
        "change.noise": "音の重みを上げる",
        "change.crowd": "混雑の重みを上げる",
        "change.seat": "座れることの重みを上げる",
        "change.calmer": "静かさを優先（時間は譲る）",
        "change.faster": "速さを優先（負荷は譲る）",
        "change.another": "別の経路",
        "reply.no_later": "それが時間内に間に合う最終の出発なので、そのままにしました。",
        "reply.no_earlier": "これより早いと電車がまだ動いていないので、そのままにしました。",
        "reply.no_direct": "この区間に乗り換えなしの経路はないため、乗り換え1回で一番良いものを残しました。",
        "reply.applied": "{changes}に変更しました。",
        "reply.already": "このプランはすでにその条件を満たしています。",
        "reply.nothing": "プランはそのままにしました。",
        "band.low": "低", "band.medium": "中", "band.high": "高",
        "stop": "駅", "stops": "駅",

        "err.no_destination": "行き先を教えてください。例：「大手町に10時までに」",
        "err.no_route": "手持ちの路線では{a}から{b}への経路が見つかりませんでした。東京メトロ・都営地下鉄の駅でお試しください。",
        "err.tight": "この路線で{time}までに余裕をもって着く便がありません。最短でも約{min}分かかります。",
        "err.no_service": "その時間は電車が動いていません。地下鉄はおおむね5:00〜0:30の運行で、ご指定の{time}は運行時間外です。",
    },
    "zh": {
        "tag.calmest": "最安静",
        "tag.balanced": "折中",
        "tag.fastest": "最晚出发",
        "tag.alt_route": "另一条路线",
        "tag.alt_time": "另一个时刻",

        "note.calmest.big": "比最晚那班早走 {min} 分钟，感官负荷降到约 {pct}%。",
        "note.calmest.small": "比最晚那班早走 {min} 分钟，负荷略有下降。",
        "note.calmest.plain": "这个时间段里最安静的一班。",
        "note.fastest.cost": "时间内赶得上的最晚一班。比最安静的那班多约 {pts} 点负荷。",
        "note.fastest.plain": "时间内赶得上的最晚一班。",
        "note.balanced": "折中方案：留有余量，又避开最挤的时候。",
        "note.alt_route": "绕行方案，走 {lines}。",
        "note.alt_route.direct": "不用换乘。",
        "note.alt_route.worse": "有更安静的选择，但你熟悉这条路的话也可以。",
        "note.alt_route.similar": "安静程度差不多，可以当作停运时的备选记下来。",
        "note.alt_time": "如果第一个方案不合适，这是另一个出发时刻。",

        "lead.no_tradeoff": "这个时间段不用取舍：时间内赶得上的最晚一班，同时也是最安静的一班，因为高峰已经过去了。下面附上其他路线供对比。",

        "detail.from": "从{station}乘{line}",
        "detail.car": "{car}号车厢",
        "detail.seat": "有座几率约 {pct}%",
        "detail.no_transfers": "无需换乘",
        "detail.transfers": "换乘 {n} 次",
        "detail.transfers.plural": "换乘 {n} 次",

        "tl.leave_home": "出门",
        "tl.leave_home.note": "到车站预留 {min} 分钟。小路通常比主干道安静。",
        "tl.station": "{station}站",
        "tl.station.note": "尽量走边上的检票口：中央通道在早高峰最挤也最吵。",
        "tl.ride": "{line} {car}号车厢",
        "tl.ride.note": "{a}→{b}，{stops}站，约 {min} 分钟。有座几率约 {seat}%。拥挤度{band}。",
        "tl.change": "在{station}换乘",
        "tl.change.note": "在{station}换乘，约 {min} 分钟。",
        "tl.arrive": "到达{station}",
        "tl.arrive.note": "有安静出口的话走那边，到了先缓一下再继续。",
        "tl.errand.note": "这个时段最空（拥挤度 {busy}/100）。{extra}",
        "tl.errand.unknown": "还没有这个地点的人流数据，没法告诉你什么时候最空。",

        "band.low": "低", "band.medium": "中", "band.high": "高",
        "stop": "站", "stops": "站",

        "change.later": "出发时间推迟约 {min} 分钟",
        "change.earlier": "出发时间提前约 {min} 分钟",
        "change.no_transfers": "不换乘",
        "change.noise": "提高噪音的权重",
        "change.crowd": "提高拥挤的权重",
        "change.seat": "提高有座的权重",
        "change.calmer": "优先安静，可以多花时间",
        "change.faster": "优先快，可以多承受一点负荷",
        "change.another": "换一条路线",
        "reply.no_later": "那已经是时间内赶得上的最后一班了，所以保持不变。",
        "reply.no_earlier": "再早电车还没开始运行，所以保持不变。",
        "reply.no_direct": "这两站之间没有不用换乘的路线，所以保留了换乘一次的最优方案。",
        "reply.applied": "已调整：{changes}。",
        "reply.already": "当前方案已经满足这个条件了。",
        "reply.nothing": "方案保持不变。",

        "err.no_destination": "告诉我你要去哪，例如「大手町10点前到」。",
        "err.no_route": "现有线路里找不到从{a}到{b}的路线。请换一个东京地铁或都营地铁的车站试试。",
        "err.tight": "这条线路没有能在 {time} 前留出余量到达的班次。最快也要约 {min} 分钟。",
        "err.no_service": "那个时间电车还没运行。地铁大致是 5:00～0:30，你指定的 {time} 不在运行时间内。",
    },
}


LANGS = ("en", "ja", "zh")


def norm_lang(lang: str) -> str:
    """Accept zh-Hans / zh-TW / ja-JP and fall back to English."""
    lang = (lang or "en").lower()
    if lang.startswith("zh"):
        return "zh"
    if lang.startswith("ja"):
        return "ja"
    return lang if lang in LANGS else "en"


def t(lang: str, key: str, **kw) -> str:
    table = S.get(norm_lang(lang)) or S["en"]
    s = table.get(key)
    if s is None:
        s = S["en"].get(key, key)
    try:
        return s.format(**kw)
    except (KeyError, IndexError):
        return s


def sep(lang: str) -> str:
    return " · "
