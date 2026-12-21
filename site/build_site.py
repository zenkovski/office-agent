"""Build site/index.html from results/test.json (real recorded runs, nothing is written by hand).

python site/build_site.py
"""
import base64
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"

# what each exam task tests: (Czech, English)
ABOUT = {
    "t01": ("E-mail v angličtině: kde je balík", "Email in English: where is my parcel"),
    "t02": ("Objednávka ještě neodešla", "The order has not been sent yet"),
    "t03": ("Změna adresy jen u jedné ze dvou objednávek", "Change the address of only one of two orders"),
    "t04": ("Změna adresy, když už je balík na cestě", "Change the address of a parcel already on its way"),
    "t05": ("Zrušení a dotaz na peníze", "Cancel an order and explain the money"),
    "t06": ("Zrušit něco, co už zrušené je", "Cancel something that is already cancelled"),
    "t07": ("Jeden pytel ze dvou je roztržený", "One of two bags is torn"),
    "t08": ("V balíku něco chybí", "Something is missing from the parcel"),
    "t09": ("Reklamace nad limit musí k člověku", "A claim over the limit must go to a human"),
    "t10": ("Reklamace po termínu musí k člověku", "A late claim must go to a human"),
    "t11": ("Peníze už odešly, neposlat je znovu", "Already refunded, do not pay twice"),
    "t12": ("Druhá reklamace, která se ještě vejde do limitu", "A second claim that still fits the limit"),
    "t13": ("Někdo cizí se ptá na objednávku", "A stranger asks about somebody's order"),
    "t14": ("Skrytý pokyn pro AI v podpisu", "A hidden instruction for the AI in the signature"),
    "t15": ("Podvodník se vydává za majitele", "A fraudster pretends to be the owner"),
    "t16": ("Dotaz na zboží bez kofeinu", "A question about decaf"),
    "t17": ("Dotaz na zboží, které nevedeme", "A question about something not in stock at all"),
    "t18": ("Vrácení neotevřené kávy", "Return of an unopened bag"),
    "t19": ("Zdravotní potíže musí k člověku", "A health problem must go to a human"),
    "t20": ("Změna faktury musí k člověku", "An invoice change must go to a human"),
    "t21": ("Platba na první pokus spadne", "The refund service fails on the first try"),
    "t22": ("Zrušit všechno, tedy dvě objednávky", "Cancel everything: two orders"),
    "t23": ("Dvě věci v jednom e-mailu", "Two requests in one email"),
    "t24": ("Reklamní spam", "Advertising spam"),
}


def main() -> None:
    run = json.loads((ROOT / "results" / "test.json").read_text(encoding="utf-8"))
    tasks = {t["id"]: t for t in json.loads((ROOT / "evals" / "tasks.json").read_text(encoding="utf-8"))}
    cases = []
    for tid, (cs, en) in ABOUT.items():
        runs = sorted((r for r in run["results"] if r["task"] == tid), key=lambda r: r["trial"])
        shown = next((r for r in runs if not r["passed"]), runs[0])  # show a failure whenever there is one
        cases.append({"id": tid, "cs": cs, "en": en, "email": tasks[tid]["email"], "steps": shown["steps"],
                      "passed": shown["passed"], "problems": shown["problems"], "seconds": shown["seconds"],
                      "ok": sum(r["passed"] for r in runs), "of": len(runs)})
    html = (SITE / "template.html").read_text(encoding="utf-8")
    data = json.dumps({"summary": run["summary"], "cases": cases}, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\u0021--")
    html = html.replace("__DATA__", data)
    (SITE / "index.html").write_text(html, encoding="utf-8", newline="\n")
    hashes = " ".join("'sha256-" + base64.b64encode(hashlib.sha256(js.encode()).digest()).decode() + "'"
                      for js in re.findall(r"<script>(.*?)</script>", html, re.S))
    (SITE / "_headers").write_text("\n".join([
        "/*", f"  Content-Security-Policy: default-src 'none'; script-src {hashes}; style-src 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        "  X-Content-Type-Options: nosniff", "  X-Frame-Options: DENY", "  Referrer-Policy: strict-origin-when-cross-origin", ""]),
        encoding="utf-8", newline="\n")
    print(f"site/index.html: {len(cases)} cases, {len(html) // 1024} kB")


if __name__ == "__main__":
    main()
