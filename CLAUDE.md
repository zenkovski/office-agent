# Office Agent: pravidla projektu

Portfolio ukázka na GitHub. AI pracovník vyřizuje e-maily cvičné pražírny, kód kontroluje, jestli práci udělal.

## Pevné zásady
- **Model navrhuje, kód rozhoduje.** Pravidla firmy jsou ve `violation()` v `office/tools.py`. Nové pravidlo = nový test.
- Akce a zápis do deníku jsou vždy v jedné transakci (`office/agent.py`).
- **Test úlohy (`t..`) se nepoužívají k ladění.** Ladí se jen na `d..`. Když se změní prompt nebo nástroje, pustit znovu obě sady a výsledek zapsat, i když je horší.
- `claude -p` přidává do kontextu e-mail účtu a dnešní datum. Vypnout to nejde. Hlídá to `NOTE`, `FOREIGN_EMAIL` a test `test_no_private_email_in_any_published_file`. Před pushem vždy pustit testy.
- Na Windows nevolat `claude.cmd` (ořízne argument na prvním novém řádku), ale přímo `claude.exe`.
- **Peníze jen s důkazem a po schválení člověkem.** Agent umí jen `propose_refund`; schvaluje `office/desk.py`. Důkaz posuzuje kód v `office/evidence.py`.
- „Oči“ (`office/vision.py`, Sonnet) jen popisují obrázek. Nikdy jim neříkat, co čekáme (číslo, gesta).
- Jádro = standardní knihovna + Pillow (otisk fotky). ffmpeg jen pro nové video.
- Fotky a videa v `evidence/` jsou z AI. Změna souboru = nový pohled očí (`cache/vision.json`).
- Všechna data jsou smyšlená, e-maily jen `@example.cz`.

## Příkazy
```
python -m pytest -q
python evals/make_tasks.py                                          # přegeneruje úlohy
python -m office.evals --split dev --trials 3                       # ladění (předplatné Claude)
python -m office.evals --split test --trials 3 --offline            # přehrání uložených rozhodnutí, 0 Kč
python site/build_site.py                                           # web z results/test.json
```
