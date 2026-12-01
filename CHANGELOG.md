# Ändringslogg

## [Unreleased]

### Nytt

* Mallartikeln väljs per miljö på publiceringssidan genom att söka fram den i HaloPSA. Den läses in på nytt vid varje publicering, så ändringar i mallen följer med. Mallen under Inställningar är standardmall.
* Publiceringen i HaloPSA kontrollerar först att artikeln finns kvar och skapar den annars på nytt. Godtas inte den valda mappen läggs artikeln i mallens mapp och skälet visas. Felmeddelanden från HaloPSA visar bara meddelandet och vad som skickades (artikel, mapp och kund).
* Rubrikraden och rubrikkolumnen i tabellerna i HaloPSA har mörk text, så att de går att läsa även i mörkt läge.
* Mapp i kunskapsbasen (FAQ-lista i HaloPSA) väljs per artikel, med hela sökvägen, till exempel Kund / Users. Utan val används mallens mapp.
* Artiklarna i HaloPSA skapas som rich text (HTML) som standard, med tabeller med ramar och fetstilta rubrikkolumner. Markdown kan väljas under Inställningar. Mallartikeln ska ha samma editor som det valda formatet.
* Servrarna grupperas i artiklar i HaloPSA. Från början blir alla servrar i miljön en sammanslagen artikel. Fler artiklar kan läggas till, varje server väljs till en artikel eller till att inte publiceras, och grupperingen sparas per miljö. Artikeln börjar med en översikt över sina servrar och har sedan ett avsnitt per server.
* Publicering i kunskapsbasen i HaloPSA via API:t. HaloPSA ställs in under Inställningar (adress, tenant, Client ID, Client Secret och en mallartikel). I miljön söker man fram kunden i HaloPSA, sätter titel per artikel och publicerar en översikt och en artikel per server. Editor, team, FAQ-lista och kundåtkomst kopieras från mallartikeln. En ny publicering uppdaterar samma artiklar.
* Export till Markdown, till exempel för kunskapsbasen i HaloPSA: en zip med hela dokumentet i en fil, en översiktsartikel och en artikel per server med servernamnet som rubrik. Samma innehåll som Word. Knappen Markdown i miljön, eller `--markdown` på kommandoraden.
* Export till KeePass XML (2.x): en grupp per miljö och en post per server. Titel är namn, FQDN och roll, URL är IP-adressen, anteckningarna har Windows, nätverk, roller och tjänster, och ikonen är server (3). Samma server får samma UUID, så en ny import uppdaterar posten. Knappen KeePass i miljön, eller `--keepass` på kommandoraden.
* Första versionen av Atlas Server, dokumentation av Windows Server-miljöer.
* Insamlare i PowerShell (`collector/Collect-AtlasServer.ps1` och `.cmd`) som bara läser. Körs lokalt på en server, eller från en adminserver mot en lista servrar över WinRM. Skriver en JSON-fil per server.
* Insamlar namn, FQDN, domän och domänroll, nätverkskort med IP, gateway och DNS, Windows-version och build, roller och funktioner, alla tjänster med tillverkare, installerade program, diskar, utdelningar, senaste uppdatering och brandväggsprofiler.
* Tjänster klassas som Windows standard, Microsoft tillagd eller tredjepart. Tjänster kan döljas per miljö.
* Webbgränssnitt i Docker med miljöer, import av JSON eller zip, serversidor, beskrivning och ansvarig per server, kundens och partnerns logotyp.
* Word-dokument i samma stil som Atlas, på svenska eller engelska, med försättsblad, översikt, iakttagelser, en sida per server och bilaga om insamlingen.
* Excel med tio flikar.
* Kommandoraden `atlas_server_cli.py build` bygger Word och Excel utan webben.
