"""Spelling suggestions from the Windows spell checker.

WebView2 hands its right-click items to Sijil's own menu, but a spelling
suggestion arrives as a command with no label: the id that replaces the word
is there, the word itself is not. Chromium on Windows takes its suggestions
from the Windows spell checker, so asking that same checker for the word gives
the labels, in the same order. The COM interfaces (spellcheck.h) have no type
library, so they are called through their vtables.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import POINTER, byref, c_void_p, c_wchar_p, wintypes

_CLSID_FACTORY = "{7AB36653-1796-484B-BDFA-E74F1DB7C1DC}"
_IID_FACTORY = "{8E018A9D-2415-4677-BF08-794EA61F94BB}"


class _GUID(ctypes.Structure):
    _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD),
                ("d4", ctypes.c_ubyte * 8)]


def _guid(text: str) -> _GUID:
    guid = _GUID()
    ctypes.oledll.ole32.CLSIDFromString(c_wchar_p(text), byref(guid))
    return guid


def _method(obj: c_void_p, index: int, *argtypes):
    """The `index`th method of a COM object's vtable, ready to call."""
    vtable = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *argtypes)(vtable[index])


def _release(obj: c_void_p) -> None:
    if obj:
        vtable = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(wintypes.ULONG, c_void_p)(vtable[2])(obj)


def language_for(word: str) -> str:
    return "ar-SA" if any("؀" <= ch <= "ۿ" for ch in word) else "en-US"


def suggest(word: str, limit: int = 5) -> list[str]:
    """The Windows spell checker's suggestions for `word`, best first; [] when
    there is no checker, no dictionary for its language, or nothing to say."""
    word = word.strip()
    if sys.platform != "win32" or not word:
        return []
    ole32 = ctypes.oledll.ole32
    initialised = False
    factory, checker, strings = c_void_p(), c_void_p(), c_void_p()
    out: list[str] = []
    try:
        try:
            ole32.CoInitializeEx(None, 2)        # apartment; S_FALSE when already in one
            initialised = True
        except OSError:
            pass                                 # RPC_E_CHANGED_MODE: usable as it is
        ole32.CoCreateInstance(byref(_guid(_CLSID_FACTORY)), None, 1,
                               byref(_guid(_IID_FACTORY)), byref(factory))
        # ISpellCheckerFactory: 3 SupportedLanguages, 4 IsSupported, 5 CreateSpellChecker
        supported = wintypes.BOOL()
        language = language_for(word)
        _method(factory, 4, c_wchar_p, POINTER(wintypes.BOOL))(factory, language, byref(supported))
        if not supported:
            return []
        _method(factory, 5, c_wchar_p, POINTER(c_void_p))(factory, language, byref(checker))
        # ISpellChecker: 5 Suggest(word, IEnumString**)
        _method(checker, 5, c_wchar_p, POINTER(c_void_p))(checker, word, byref(strings))
        # IEnumString: 3 Next(celt, LPOLESTR*, fetched*) - S_FALSE at the end
        next_ = _method(strings, 3, wintypes.ULONG, POINTER(c_void_p), POINTER(wintypes.ULONG))
        while len(out) < limit:
            text, fetched = c_void_p(), wintypes.ULONG()
            if next_(strings, 1, byref(text), byref(fetched)) != 0 or not fetched.value:
                break
            out.append(ctypes.wstring_at(text.value))
            ole32.CoTaskMemFree(text)
    except OSError:
        return out
    finally:
        _release(strings)
        _release(checker)
        _release(factory)
        if initialised:
            ole32.CoUninitialize()
    return out
