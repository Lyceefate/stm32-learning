"""Compare one command dispatch against the pre-CMD commit, using host stubs."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile

BASE = "9b62170c10e0dfb37992b18d582d50325b68a4b0"
STUB = r"""
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cmd.h"
#define LED0_GPIO_Port 0
#define LED0_Pin 1
#define GPIO_PIN_RESET 0
#define GPIO_PIN_SET 1
#define PWR_NORMAL 0
#define HAL_GPIO_WritePin(a,b,c) printf("gpio%d ",c)
#define HAL_Delay(x) printf("delay%d ",x)
#define NVIC_SystemReset() printf("rebooted ")
#define Motor_GetDuty(a) (*(a))
#define Axis_Reset(a,b,c,d,e) do { \
    printf("reset%d%d%d ",(a)==&motor_a,(c)==&pid_a,(d)==&ss_a); \
    (b)->locked=0; *(e)=0; \
} while(0)

int main(void)
{
    const char *inputs[] = {
        "speed 65","speedb 100","speed 0","speedb 200","speed -10","speedb 300",
        "speed 12.5","speed abc","speedb 65abc","speed 0.5","speed","led on",
        "led off","reseta","resetb","reset","help","reboot","testa","testb",
        "hello","resetx"
    };

    for (int i=0; i<22; ++i)
    for (int s=0; s<128; ++s)
    {
        char rx_buf[32];
        strcpy(rx_buf, inputs[i]);
        int cmd_ready=1, rx_len=(int)strlen(rx_buf);
        struct { int locked; } fault_a={s&1}, fault_b={!!(s&2)};
        int motor_a=s&8?600:700, motor_b=s&16?600:700;
        int pid_a, pid_b, ss_a, ss_b;
        float target_rpm=64, target_rpm_b=51;
#if FAULT_TEST_ENABLE
        struct { int state; } pwr={!!(s&4)};
        float actual_rpm=s&32?1.0f:65.0f, actual_rpm_b=s&64?1.0f:65.0f;
        int test_fault_a=0, test_fault_b=0;
#endif
        printf("CASE %d %d %s | ",i,s,inputs[i]);
"""
TAIL = r"""
#if FAULT_TEST_ENABLE
        printf("inject%d%d ",test_fault_a,test_fault_b);
#endif
        printf("%.4f %.4f %d%d %d%d\n",target_rpm,target_rpm_b,
               fault_a.locked,fault_b.locked,cmd_ready,rx_len);
    }
    return 0;
}
"""


def run_case(repo, tmp, compiler, source, tag, flag):
    start = source.index("if (cmd_ready)")
    end = source.index("/* USER CODE END WHILE */", start)
    src = tmp / (tag + ".c")
    src.write_text(STUB + source[start:end] + TAIL, encoding="utf-8")
    exe = tmp / (tag + ".exe")
    inc = str(repo / "Core/Inc")
    files = [str(src)]
    if tag == "new":
        files.append(str(repo / "Core/Src/cmd.c"))
    macro = f"FAULT_TEST_ENABLE={flag}"
    if Path(compiler).stem.lower() == "cl":
        args = ["/nologo", "/utf-8", "/W4", "/D_CRT_SECURE_NO_WARNINGS",
                "/D"+macro, "/I"+inc, "/Fe"+str(exe)]
    else:
        args = ["-std=c11", "-Wall", "-D"+macro, "-I"+inc, "-o", str(exe)]
    subprocess.run([compiler, *args, *files], cwd=tmp, check=True)
    data = subprocess.check_output([str(exe)], cwd=tmp).split(b"CASE ")[1:]
    if len(data) != 2816:
        raise SystemExit(f"Unexpected case count: {len(data)}")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", nargs="?", type=Path, default=Path(__file__).resolve().parents[1])
    repo = parser.parse_args().repo.resolve()
    cc = shutil.which("cl") or shutil.which("gcc") or shutil.which("clang")
    if not cc:
        raise SystemExit("Use a VS Developer Command Prompt or install a native GCC/Clang.")
    old = subprocess.check_output(["git", "show", BASE+":Core/Src/main.c"], cwd=repo).decode()
    new = (repo / "Core/Src/main.c").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory() as folder:
        for flag in (0, 1):
            before = run_case(repo, Path(folder), cc, old, "old", flag)
            after = run_case(repo, Path(folder), cc, new, "new", flag)
            for x, y in zip(before, after):
                if x != y:
                    raise SystemExit(f"FAIL FAULT_TEST_ENABLE={flag}\nold: {x!r}\nnew: {y!r}")
            print(f"PASS FAULT_TEST_ENABLE={flag}: {len(before)} comparisons")


if __name__ == "__main__":
    main()
