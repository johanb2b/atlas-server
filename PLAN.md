# Plan: Atlas Server

Mål: dokumentera Windows Server-miljöer på samma sätt som Atlas dokumenterar virtualiseringsmiljöer, med Word och Excel som resultat.

## Beslut

| Datum | Beslut |
|---|---|
| 2026-11-26 | Namnet är Atlas Server. Eget repo, inte en plattform i Atlas. |
| 2026-11-26 | Insamlingen görs med ett PowerShell-skript som bara läser, lokalt eller från en adminserver över WinRM. Ingen Python på servrarna. |
| 2026-11-26 | Webben i Docker importerar filerna. Insamling över nätet direkt från containern blir en senare fas. |

## Fas 1: Första versionen (Claude, klar 2026-11-26)

- [x] Insamlare i PowerShell, lokalt och mot en lista servrar över WinRM.
- [x] Modell med klassning av tjänster och roller, iakttagelser.
- [x] Word i Atlas stil och Excel med tio flikar, svenska och engelska.
- [x] Webbgränssnitt i Docker: miljöer, import av JSON och zip, serversidor, beskrivning, logotyper, export.
- [x] Kommandoraden `atlas_server_cli.py build`.
- [x] Röktest med påhittade exempelfiler.

### Antaganden i fas 1

Gjorda utan att fråga. Ändra gärna.

* **Standardtjänster:** en tjänst är Windows standard när programfilen ligger i Windows-katalogen och Microsoft är tillverkare, eller är Defender eller Edge. Roller som DNS och AD DS har sina tjänster i Windows-katalogen och syns därför under roller, inte bland tilläggstjänsterna.
* **Standardroller och funktioner** står i `DEFAULT_FEATURES` i `server_model.py`, efter vad en ny installation av 2016 till 2025 brukar ha. SMB 1.0 räknas med flit inte som standard.
* **Miljöer:** en miljö per kund eller del av en kund. Samma servernamn i en miljö ersätts av den nyaste insamlingen.
* **Port 8090** i Docker, så att Atlas på 8080 kan köras på samma värd.
* **Iakttagelser:** support från Microsoft, SMB 1.0, brandvägg av, lite ledigt diskutrymme, gamla uppdateringar och insamling utan administratörsrätt.

## Export till KeePass (Claude, klar 2026-11-26)

- [x] KeePass XML (2.x) per miljö, i webben och på kommandoraden.

Antaganden: rollen i titeln är serverns beskrivning från webben, annars tillagda roller, annars domänrollen. FQDN skrivs med små bokstäver. Användarnamn och lösenord är tomma. UUID räknas fram ur miljö och servernamn, så att en ny import uppdaterar posterna.

## Export till Markdown (Claude, klar 2026-12-01)

- [x] Zip med hela dokumentet, översikt och en artikel per server, i webben och på kommandoraden. Byggs från samma block som Word.
- [ ] Kontrollera hur tabellerna ser ut i kunskapsbasen i HaloPSA. Renderar den inte Markdown kan en HTML-variant behövas.

## Publicering i HaloPSA (Claude, klar 2026-12-01)

- [x] Inställningar för HaloPSA i webben, med test av anslutningen och inläsning av mallartikeln.
- [x] Kundsök, egna titlar och publicering. Ny publicering uppdaterar samma artiklar.
- [x] Mapp (FAQ-lista) per artikel (2026-12-01). Att kontrollera mot riktig HaloPSA: att `faqlists` med id och namn räcker, och om fältet Primary FAQ list behöver sättas separat.
- [x] Rich text (HTML) som standard, Markdown som val (2026-12-01).
- [x] Servrar grupperas i artiklar (2026-12-01): från början en sammanslagen artikel, fler kan läggas till och varje server väljs till en artikel eller till att inte publiceras.
- [x] Simulator i `tests/mock_halo.py` och test i röktestet.
- [ ] Kontrollera mot riktig HaloPSA (Johan): att editorn blir Markdown, att kundåtkomsten blir rätt och att tabellerna visas. Strukturen i `kbentryclientaccess` i simulatorn är påhittad och ska bytas mot den från en riktig mallartikel.
- [ ] Koppla artikeln till serverns asset i HaloPSA (`devices` i artikeln), om servrarna finns som assets.

## Fas 2: Kontroll mot riktiga servrar (Johan, sedan Claude)

- [ ] Kör insamlaren lokalt på en ny Windows Server 2022 eller 2025 och importera filen.
- [ ] Kör insamlaren från en adminserver mot två eller tre servrar.
- [ ] Gå igenom listan över tilläggstjänster: finns något som borde räknas som standard, eller tvärtom? Justera `classify_service` och `DEFAULT_FEATURES`.
- [ ] Anonymisera en riktig fil och lägg den i `tests/data/`. Ett anonymiseringsverktyg som i Atlas behövs först.

## Fas 3: Windows-paket (Claude)

- [ ] Webben som Windows-paket utan Docker, byggt av GitHub som i Atlas (python.exe från python.org, bara ren Python).

## Fas 4: Insamling över nätet från webben (fråga Johan först)

Skriv in ett servernamn i webben och hämta uppgifterna direkt. Kräver WinRM från Linux och därmed nya bibliotek (pywinrm med NTLM eller Kerberos), som inte är ren Python. Alternativ som inte kräver nya beroenden:

* Windows-paketet (fas 3) anropar insamlaren med `Invoke-Command` via PowerShell, på samma sätt som Hyper V i Atlas.
* En liten agent på en adminserver som kör insamlaren och skickar filerna till webben.

## Att bekräfta med Johan

* Fler uppgifter i dokumentet? Till exempel lokala administratörer, schemalagda aktiviteter, lyssnande portar, certifikat eller IIS-webbplatser.
