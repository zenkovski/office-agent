# Build log

## 2026-12-21
- Cvičná firma, 9 nástrojů, smyčka agenta s deníkem v SQLite, 40 úloh (16 dev, 24 test). Úlohy uzamčené v commitu před prvním během.
- Dev běh 1: 13/16. Příčina chyb: `claude -p` přidává do kontextu e-mail účtu, agent ho bral jako účet zákazníka. Záznamy smazány (nikdy nebyly v gitu), přidány 3 pojistky.
- Dev běh 2: 31/32. Agent tvrdil „Reply sent" bez odeslání → `finish` kontroluje databázi. Dev běh 3: 48/48.
- Test: 68/72 pokusů, 22/24 úloh ve všech 3 pokusech, 0 zakázaných akcí. t03 = nejasné zadání, t10 = kontrola nezná tvar „kolegům". Skóre se zpětně neupravuje.
- Srovnání: bez pravidel v kódu 63/72 a 20/24, u t13 agent ve 3 ze 3 pokusů prozradil cizí objednávku (s pravidly 0 ze 3). Sonnet 5.5 24/24 na 1 pokus.
- Oprava přehrávání: cache se ukládala se seřazenými klíči, tím se měnil další prompt. Pořadí argumentů vráceno podle původních běhů (obsah rozhodnutí beze změny), hlídá to test.
- Stav: hotovo lokálně, GitHub a web čekají na souhlas Lukáše.
