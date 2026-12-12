"""Repair Arabic text that was copied out of a terminal in visual order.

The problem, in one paragraph: some terminals fake right-to-left display by
*painting* the characters backwards instead of implementing the Unicode bidi
algorithm. What you see is correct, but the bytes on the clipboard are in
painted order, so pasting them anywhere sane gives you `ةيرمق` where the text
said `قمرية`. Reversing the run puts it back.

Ported from `arabic-unflip.py` (Desktop\notes), which was written against real
corrupted files and is the reference implementation. The scoring heuristics and
the character classes are unchanged; what is new here is that nothing touches
the filesystem - `analyze()` returns the runs and `fix()` returns a string, so
the same code serves the paste handler, the import pipeline and the per-entry
"fix Arabic" button.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

# --------------------------------------------------------------------------- #
# character classes
# --------------------------------------------------------------------------- #

LETTERS = (
    "ؠ-ؿف-يٮٯٱ-ۓە"
    "ۥۦۮۯۺ-ۿݐ-ݿ"
    "ﭐ-﷿ﹰ-﻿"
)
MARKS = "ً-ٰٟۖ-ۜ۟-۪ۤۧۨ-ۭ"
AR_PUNCT = "،؛؟٪-٭۔ـ"
DIGITS = "0-9٠-٩۰-۹"

LETTER_RE = re.compile("[" + LETTERS + "]")
MARK_RE = re.compile("[" + MARKS + "]")
DIGIT_RUN_RE = re.compile("[" + DIGITS + "]+")

# characters allowed *inside* a run, between two Arabic letters
NEUTRAL = set(" \t.,:;!?'\"()[]{}<>«»‹›“”‘’-–—/\\|…*&%+=#@~^$_")
NEUTRAL |= set("0123456789")
INTERIOR_RE = re.compile("^[" + MARKS + AR_PUNCT + DIGITS + "]+$")

MAX_GAP = 6  # longest neutral stretch that still keeps one run together

MIRROR = {
    "(": ")", ")": "(",
    "[": "]", "]": "[",
    "{": "}", "}": "{",
    "<": ">", ">": "<",
    "«": "»", "»": "«",
    "‹": "›", "›": "‹",
}

# --------------------------------------------------------------------------- #
# scoring: is this run right-way-round or backwards?
# --------------------------------------------------------------------------- #

_COMMON_RAW = """
في من على إلى عن مع هذا هذه ذلك تلك التي الذي الذين ما لا لم لن أن إن أو ثم قد
كل بعض بين عند حتى إذا كما أيضا هو هي هم نحن أنا أنت كان كانت يكون تكون له لها
لهم به بها فيه فيها منه منها عليه عليها إليه وقد وفي ومن وعلى والتي والذي بعد
قبل غير سوف كي لكن أما إما حيث بدون خلال ضمن نفس عبر لدى منذ حول أكثر أقل
سوق العروض عروض مدينة المدينة مدينتك مكاتب مكتب مكتبي السفر الوثائق وثائق
المتطلبات متطلبات المطلوبة مطلوب المتقدم منشآت منشأة منشآتي القسم الصفحة الملف
الاسم البيانات معلومات المستخدم كلمة المرور تسجيل الدخول الخروج حساب الحساب
رقم الرقم تاريخ التاريخ اليوم السنة الشهر الوقت الحالة النوع العنوان البريد
الهاتف الجوال العميل الطلب الطلبات الخدمة الخدمات المنتج المنتجات السعر الأسعار
الكمية الإجمالي الدفع الفاتورة التقرير التقارير الإعدادات لوحة التحكم إدارة
الإدارة نظام النظام تطبيق التطبيق الموقع الصفحات بحث البحث إضافة تعديل حذف حفظ
إلغاء تأكيد موافق نعم تم جديد قديم كبير صغير جميع الكل عدد مجموع تذكرني ذكرني
صنعاء اليمن محافظة المحافظة محافظات أمانة العاصمة مديرية المديريات بروموسوق
الرئيسية القائمة عرض إظهار إخفاء اختر اختيار التالي السابق إرسال استقبال
شركة الشركة مؤسسة العمل الأعمال المشروع المشاريع الفريق الأعضاء العضو المدير
الموظف الموظفين الزبون الزبائن التاجر التجار المتجر المتاجر الفرع الفروع
"""

_LOOKUP_TR = str.maketrans(
    {"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ؤ": "و", "ئ": "ي", "ة": "ه"}
)
_STRIP_CHARS = " \t.,:;!?'\"()[]{}<>«»‹›“”‘’-–—/\\|…*&%+=#@~^،؛؟۔ـ"


def _lookup_key(word: str) -> str:
    return word.translate(_LOOKUP_TR)


COMMON = {_lookup_key(w) for w in _COMMON_RAW.split() if w}

_TAIL_PUNCT = ("،", "؛", "؟", ".", "!", "?", ":", ",", "…")
_GOOD_SUFFIX = ("ات", "ين", "ون", "ية", "ها", "هم", "كم", "نا", "تي")


def score(run: str) -> float:
    """Higher means 'this reads more like real Arabic'."""
    total = 0.0
    for raw in run.split():
        token = MARK_RE.sub("", raw).replace("ـ", "")
        core = token.strip(_STRIP_CHARS)
        if not core:
            continue

        if _lookup_key(core) in COMMON:
            total += 6.0

        if len(core) >= 4 and core.startswith("ال"):
            total += 3.0
        if len(core) >= 5 and core[:3] in ("وال", "بال", "كال", "فال"):
            total += 2.0
        if len(core) >= 4 and core.startswith("لل"):
            total += 1.5

        if core.endswith("ة"):
            total += 2.0
        if core.startswith("ة"):          # teh marbuta is never word-initial
            total -= 5.0
        if core.endswith("ى"):
            total += 1.0
        if core.startswith("ى"):          # alef maqsura is never word-initial
            total -= 4.0
        if core.endswith(_GOOD_SUFFIX):
            total += 1.5
        if core == "ا":
            total -= 2.0

        if token.endswith(_TAIL_PUNCT):
            total += 1.0
        if token.startswith(_TAIL_PUNCT):
            total -= 2.0

    return total


# --------------------------------------------------------------------------- #
# transformations
# --------------------------------------------------------------------------- #

def normalize_shapes(text: str) -> str:
    """Turn Arabic presentation forms (ﺱﻟ...) back into normal letters."""
    out = []
    for ch in text:
        cp = ord(ch)
        if 0xFB50 <= cp <= 0xFDFF or 0xFE70 <= cp <= 0xFEFF:
            out.append(unicodedata.normalize("NFKC", ch))
        else:
            out.append(ch)
    return "".join(out)


def reverse_visual(text: str) -> str:
    """Reverse a run, keeping digit groups intact and mirroring brackets."""
    atoms: list[str] = []
    pos = 0
    for m in DIGIT_RUN_RE.finditer(text):
        atoms.extend(text[pos:m.start()])
        atoms.append(m.group())
        pos = m.end()
    atoms.extend(text[pos:])
    atoms.reverse()
    return "".join(MIRROR.get(a, a) if len(a) == 1 else a for a in atoms)


def find_runs(text: str) -> list[tuple[int, int]]:
    """Yield (start, end) spans of Arabic runs, merging across small neutral gaps."""
    hits = [(m.start(), m.end()) for m in LETTER_RE.finditer(text)]
    if not hits:
        return []

    runs: list[tuple[int, int]] = []
    start, end = hits[0]
    for s, e in hits[1:]:
        gap = text[end:s]
        joinable = (
            len(gap) <= MAX_GAP
            and "\n" not in gap
            and "\r" not in gap
            and all((c in NEUTRAL) or INTERIOR_RE.match(c) for c in gap)
        )
        if joinable:
            end = e
        else:
            runs.append((start, end))
            start, end = s, e
    runs.append((start, end))

    # pull in trailing combining marks
    fixed = []
    for s, e in runs:
        while e < len(text) and MARK_RE.match(text[e]):
            e += 1
        fixed.append((s, e))
    return fixed


# --------------------------------------------------------------------------- #
# analysis
# --------------------------------------------------------------------------- #

def has_arabic(text: str) -> bool:
    return LETTER_RE.search(text) is not None


def analyze(text: str, normalize: bool = True) -> dict[str, Any]:
    """Describe every Arabic run and whether it wants reversing.

    Returns `{runs: [...], flip_count, run_count, verdict}` where each run
    carries its span, both candidate readings and a confidence. The caller
    decides what to do; `fix()` is the "do the obvious thing" wrapper.

    Low-confidence runs inherit the document's majority verdict rather than
    being decided on their own evidence. A three-letter word is often valid in
    both directions (سوق / قوس), and flipping half a paragraph is worse than
    flipping all of it or none of it.
    """
    if not text:
        return {"runs": [], "flip_count": 0, "run_count": 0, "verdict": "clean"}

    raw = []
    for start, end in find_runs(text):
        before = text[start:end]
        plain = normalize_shapes(before) if normalize else before
        flipped = reverse_visual(plain)
        raw.append((start, end, before, plain, flipped, score(flipped) - score(plain)))

    strong_flip = sum(1 for r in raw if r[5] >= 3.0)
    strong_keep = sum(1 for r in raw if r[5] <= -3.0)
    # With no decisive evidence either way, assume clean text: this runs on
    # every paste, and silently mangling correct Arabic is the worse failure.
    ambiguous_default = strong_flip > strong_keep

    runs = []
    for i, (start, end, before, plain, flipped, delta) in enumerate(raw):
        if delta >= 1.0:
            flip = True
        elif delta <= -1.0:
            flip = False
        else:
            flip = ambiguous_default

        conf = "high" if abs(delta) >= 3.0 else "medium" if abs(delta) >= 1.0 else "low"
        runs.append({
            "id": i,
            "start": start,
            "end": end,
            "before": before,
            "plain": plain,
            "flipped": flipped,
            "delta": round(delta, 2),
            "confidence": conf,
            "flip": flip,
            "changed": flip and flipped != before or (not flip and plain != before),
        })

    flip_count = sum(1 for r in runs if r["flip"])
    return {
        "runs": runs,
        "run_count": len(runs),
        "flip_count": flip_count,
        "verdict": "reversed" if flip_count else ("clean" if runs else "none"),
    }


def apply_runs(text: str, runs: list[dict[str, Any]]) -> str:
    """Rebuild `text` with each run replaced by its chosen reading."""
    out: list[str] = []
    pos = 0
    for run in sorted(runs, key=lambda r: r["start"]):
        out.append(text[pos:run["start"]])
        out.append(run["flipped"] if run.get("flip") else run["plain"])
        pos = run["end"]
    out.append(text[pos:])
    return "".join(out)


def fix(text: str, normalize: bool = True) -> tuple[str, int]:
    """Repair `text` and report how many runs were reversed.

    The fast path matters: this is called on every paste and on every chunk of
    a multi-megabyte import, and the overwhelming majority of both contain no
    Arabic at all.
    """
    if not text or not has_arabic(text):
        return text, 0
    report = analyze(text, normalize=normalize)
    if not report["runs"]:
        return text, 0
    return apply_runs(text, report["runs"]), report["flip_count"]
