r"""Drive a page over the Chrome DevTools Protocol - the window harness's, or
any WebView2/Chrome with a debugging port.

    python tools/cdp.py steps.py [--port 9340] [--page 0]

`steps.py` is the body of an async function with these in scope:
    await ev(js)                      evaluate, awaiting promises; returns the value
    await mouse(x, y, button='right') press and release (button='left' to click)
    await key('ArrowDown'[, code, modifiers, text])   modifiers: 2 = Ctrl, 8 = Shift
    await typ('text')                 insert text where the focus is
    await shot('out.png')             screenshot of the page only
    await send(method, **params)      any CDP command
    await sleep(s), print, json
Write JS newlines as String.fromCharCode(10): backslashes in these strings
pass through two layers of quoting.
"""

import argparse
import asyncio
import base64
import json
import urllib.request

import websockets

VK = {"ArrowDown": 40, "ArrowUp": 38, "ArrowLeft": 37, "ArrowRight": 39,
      "Enter": 13, "Tab": 9, "Escape": 27, "Delete": 46, "Backspace": 8}


async def run(script: str, port: int, index: int) -> None:
    tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
    page = [t for t in tabs if t["type"] == "page"][index]
    async with websockets.connect(page["webSocketDebuggerUrl"], max_size=None) as ws:
        counter = 0

        async def send(method, **params):
            nonlocal counter
            counter += 1
            await ws.send(json.dumps({"id": counter, "method": method, "params": params}))
            while True:
                message = json.loads(await ws.recv())
                if message.get("id") == counter:
                    return message

        async def ev(js):
            reply = await send("Runtime.evaluate", expression=js, awaitPromise=True, returnByValue=True)
            result = reply.get("result", {})
            if "exceptionDetails" in result:
                return "EXCEPTION " + json.dumps(result["exceptionDetails"])[:600]
            return result.get("result", {}).get("value")

        async def mouse(x, y, button="right", count=1):
            for kind in ("mousePressed", "mouseReleased"):
                await send("Input.dispatchMouseEvent", type=kind, x=x, y=y, button=button, clickCount=count)

        async def key(name, code=None, modifiers=0, text=None):
            vk = VK.get(name) or (ord(name.upper()) if len(name) == 1 else 0)
            base = dict(key=name, code=code or name, modifiers=modifiers, windowsVirtualKeyCode=vk)
            await send("Input.dispatchKeyEvent", type="keyDown", **base, **({"text": text} if text else {}))
            await send("Input.dispatchKeyEvent", type="keyUp", **base)

        async def typ(text):
            await send("Input.insertText", text=text)

        async def shot(path):
            reply = await send("Page.captureScreenshot", format="png")
            with open(path, "wb") as out:
                out.write(base64.b64decode(reply["result"]["data"]))

        scope = dict(ev=ev, mouse=mouse, key=key, typ=typ, shot=shot, send=send,
                     sleep=asyncio.sleep, json=json, print=print)
        body = "\n".join("    " + line for line in script.splitlines()) or "    pass"
        exec("async def _steps():\n" + body, scope)
        await scope["_steps"]()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("script")
    parser.add_argument("--port", type=int, default=9340)
    parser.add_argument("--page", type=int, default=0)
    args = parser.parse_args()
    with open(args.script, encoding="utf-8") as source:
        asyncio.run(run(source.read(), args.port, args.page))


if __name__ == "__main__":
    main()
