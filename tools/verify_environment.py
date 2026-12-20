import json
from pathlib import Path
import subprocess


def command(*args):
    result = subprocess.run(["docker","compose",*args],capture_output=True,text=True,check=True,timeout=30)
    return result.stdout.strip(),result.stderr.strip()

raw,_ = command("ps","--format","json")
try:
    records=json.loads(raw)
    records=records if isinstance(records,list) else [records]
except json.JSONDecodeError:
    records=[json.loads(line) for line in raw.splitlines() if line.strip()]
services=[{"service":item["Service"],"state":item["State"],"health":item.get("Health","")} for item in records]
assert {item["service"] for item in services} == {"api","worker","ui"}
assert all(item["state"]=="running" and item["health"]=="healthy" for item in services),services
pip={}
for service in ("api","worker"):
    text,_=command("exec","-T",service,"python","-m","pip","check")
    assert "No broken requirements found" in text
    pip[service]=text
_,nginx=command("exec","-T","ui","nginx","-t")
assert "test is successful" in nginx
font,_=command("exec","-T","api","fc-match","Noto Sans CJK KR")
assert "Noto Sans CJK" in font
result={"status":"passed","services":services,"pip_check":pip,"nginx":"passed","korean_font":font,
        "scope":"Docker runtime compatibility; not a dependency vulnerability audit or Windows EXE validation"}
root=Path(__file__).resolve().parents[1]
version=(root/"VERSION.txt").read_text().strip()
(root/"docs/reports"/("v"+version)/"environment-verification.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
print(json.dumps(result,ensure_ascii=False,indent=2))
