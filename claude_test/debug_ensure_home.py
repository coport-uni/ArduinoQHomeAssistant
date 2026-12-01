# Live check of SequenceExecutor._step_ensure_home against the real phone (one-off; delete after PR #59-fix merges).
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, "/tmp/mh_test")

from custom_components.myhyundai_aircon.adb_client import AdbClient  # noqa: E402
from custom_components.myhyundai_aircon.executor import SequenceExecutor  # noqa: E402
from custom_components.myhyundai_aircon.recipe import load_recipe  # noqa: E402

RECIPE = Path(
    "/tmp/mh_test/custom_components/myhyundai_aircon/recipes/default.json"
)


async def focus(client: AdbClient) -> str:
    out = await client.async_shell("dumpsys window | grep mCurrentFocus")
    return out.strip().splitlines()[-1].strip()


async def main() -> None:
    client = AdbClient("192.168.31.113", 5555, "/home/arduino/.android/adbkey")
    await client.async_connect()
    executor = SequenceExecutor(client, load_recipe(RECIPE), "840x2289")
    scenarios = {
        "settings app in front": ["am start -a android.settings.SETTINGS"],
        "settings + shade expanded": [
            "am start -a android.settings.SETTINGS",
            "cmd statusbar expand-notifications",
        ],
        "quick settings expanded": ["cmd statusbar expand-settings"],
        # Safe only while the phone has no PIN; with one this locks it.
        "screen off (sleep)": ["input keyevent KEYCODE_SLEEP"],
        "screen off + settings": [
            "am start -a android.settings.SETTINGS",
            "input keyevent KEYCODE_SLEEP",
        ],
    }
    for name, setup in scenarios.items():
        for command in setup:
            await client.async_shell(command)
            await asyncio.sleep(1.5)
        before = await focus(client)
        await executor._step_ensure_home()
        print(f"{name}: before={before!r} -> after={await focus(client)!r}")
    await client.async_close()


asyncio.run(main())
