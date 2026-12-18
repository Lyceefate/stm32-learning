"""Run the production CMD parser and speed handlers on a desktop C compiler."""
import argparse
import itertools
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

# Compile the actual A/B speed cases and helper. Do not call MCU reset or HAL.
TEMPLATE = r"""
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include "cmd.h"

@HELPER@

int main(void)
{
    char line[64];
    while (fgets(line, sizeof line, stdin)) {
        line[strcspn(line, "\r\n")] = '\0';
        CMD_Result_t cmd = CMD_Parse(line);
        for (int mask = 0; mask < 4; ++mask) {
            struct { uint8_t locked; } fault_a = {(uint8_t)(mask & 1)};
            struct { uint8_t locked; } fault_b = {(uint8_t)((mask >> 1) & 1)};
            float target_rpm = 64.0f, target_rpm_b = 51.0f;
            printf("%d %d %.9g ", (int)cmd.type, (int)cmd.status, (double)cmd.value);
            switch (cmd.type) {
@DISPATCH@
                default: return 2;
            }
            printf("%.9g %.9g\n", (double)target_rpm, (double)target_rpm_b);
        }
    }
    CMD_Result_t unknown = {CMD_SPEED_A, 150.0f, (CMD_Status_t)99};
    float target = 64.0f;
    HandleSpeedCommand(&unknown, &target, 0, "speed", "reseta", 'A');
    return target != 64.0f;
}
"""


def build(repo, tmp, compiler):
    main = (repo / "Core/Src/main.c").read_text(encoding="utf-8")
    start = main.index("static void HandleSpeedCommand(")
    helper = main[start:main.index("void HAL_UART_RxCpltCallback", start)]
    start = main.index("case CMD_SPEED_A:")
    dispatch = main[start:main.index("case CMD_LED_ON:", start)]
    source = tmp / "validation.c"
    source.write_text(TEMPLATE.replace("@HELPER@", helper).replace("@DISPATCH@", dispatch),
                      encoding="utf-8")
    exe = tmp / "validation.exe"
    inc = str(repo / "Core/Inc")
    if Path(compiler).stem.lower() == "cl":
        flags = ["/nologo", "/W4", "/utf-8", "/I"+inc, "/Fe"+str(exe)]
    else:
        flags = ["-std=c11", "-Wall", "-I"+inc, "-o", str(exe)]
    subprocess.run([compiler, *flags, str(source), str(repo / "Core/Src/cmd.c")],
                   cwd=tmp, check=True)
    return exe


def arguments():
    manual = ["0", "0.0", "1", "1.5", "200", "200.1", "201", "300", "65.5",
              "87.68", "50.25", "65.99", " 65.5  ", "0.01", "0.5", "0.999",
              "abc", "65abc", "65   abc", "65 100", "6 5", "+65", "-10",
              "0x10", "6.5e1", "6..5e1", "65.", ".65", "65.5.2", "nan",
              "inf", "65\t", "\t65", "0010"]
    for n in range(5):
        manual.extend("".join(chars) for chars in itertools.product("01. a", repeat=n))
    return list(dict.fromkeys(manual))


def expected(arg):
    if not re.fullmatch(r" *[0-9]+(?:\.[0-9]+)? *", arg):
        return 1, 0.0
    value = float(arg)
    if value == 0 or 1 <= value <= 200:
        return 0, value
    return 2, 0.0


def verify(exe):
    cases = [(axis, name, arg) for axis, name in enumerate(("speed", "speedb"))
             for arg in arguments()]
    data = "".join(f"{name} {arg}\n" for _, name, arg in cases)
    # The Windows C runtime in text mode can emit CR CR LF for explicit CR LF.
    output = subprocess.check_output([str(exe)], input=data.encode("ascii"))
    lines = output.replace(b"\r", b"").decode("ascii").splitlines()
    if len(lines) != 8*len(cases)+1 or lines[-1] != "ERR speed unknown status":
        raise SystemExit("FAIL: reply count or unknown status fallback")
    for n, (axis, name, arg) in enumerate(cases):
        status, value = expected(arg)
        for mask in range(4):
            j = 8*n + 2*mask
            kind, code, parsed, reply = lines[j].split(" ", 3)
            targets = [64.0, 51.0]
            if mask & (1 << axis):
                want = ("ERR A fault, send reseta", "ERR B fault, send resetb")[axis]
            elif status == 1:
                want = f"ERR {name} invalid format"
            elif status == 2:
                want = f"ERR {name} 0 or 1~200"
            else:
                targets[axis] = value
                tenths = int(value * 10 + 0.5)
                want = f"OK {name}={tenths//10}.{tenths%10}"
            got = list(map(float, lines[j+1].split()))
            if not (int(kind) == axis+1 and int(code) == status and reply == want
                    and abs(float(parsed)-value) < 1e-5 and len(got) == 2
                    and all(abs(x-y) < 1e-5 for x, y in zip(got, targets))):
                raise SystemExit(f"FAIL {name} {arg!r} mask={mask}: {lines[j:j+2]!r}; "
                                 f"expected {status}, {want!r}, {targets}")
    print(f"PASS {len(cases)} commands x 4 lock combinations = {len(cases)*4} checks")
    print("PASS unknown status rejected, target unchanged")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", nargs="?", type=Path, default=Path(__file__).resolve().parents[1])
    repo = parser.parse_args().repo.resolve()
    compiler = shutil.which("cl") or shutil.which("gcc") or shutil.which("clang")
    if not compiler:
        raise SystemExit("Use a VS Developer Command Prompt or a native GCC/Clang.")
    with tempfile.TemporaryDirectory() as tmp:
        verify(build(repo, Path(tmp), compiler))


if __name__ == "__main__":
    main()
