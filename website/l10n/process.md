# Process: from the English page to another language

Written after the Brazilian Portuguese pilot (24 December 2026) so that Spanish and French can start without its author. Neither is started. The evidence is one page in one language, without a native reader.

Below, PT is the pilot's working folder (`l10n/pt`; its files are kept in `website/l10n`), and NEW is the folder of the new language beside it, such as `l10n/es`.

## Order of work (about 12 to 15 minutes if nothing surprises; the pilot took about 20)

### 1. Decide first (someone must say this, the panel cannot)

- Which country or countries. Spanish: Spain, one country of Latin America, or one neutral text. French: France, Belgium, Switzerland, Canada.
- Form of address. Proposal: "usted" and "vous".
- Which local example replaces an American one (step 3 finds candidates).

### 2. Set up

    mkdir -p NEW/check && cd NEW
    cp PT/{split.py,keys.json,build.py,plain.py,shots.sh,clicktest.mjs,run.sh,txt.py,lang.json,extra.json,merge.py,BRIEF.template.md} .
    python3 split.py ../../reuse/docs/license-request.html en.json

- It must print 85 and no warning. With a warning the English has new strings: add their names to `keys.json` at their place (a letter after the number before, such as 028a-p). The names are the same in all languages, so the notes of the pilot fit.
- `lang.json`: set `dir`, `lang`, `og`, and in `alternates` **every** language that exists, the pilot's too. Then add the new line to the `lang.json` of each older language and build it again: hreflang must point both ways between all versions. The English page needs all lines as well.
- `extra.json`: translate the line at the top (link to the English page, other pages are in English) and the line at the bottom (error in the translation). The rest of the setup was tried once in an empty folder: it builds the Portuguese page again, byte for byte.

### 3. Sources and glossary

Read robots.txt of a host **as a step of its own, before** any other request to it. Leave out these seven portals: dados.antt.gov.br, dados.recife.pe.gov.br, dados.pbh.gov.br, dados.prefeitura.sp.gov.br, dados.es.gov.br, dados.mg.gov.br, dados.rs.gov.br.

1. **Creative Commons.** Fetch, and note 200 or 404: `licenses/by/4.0/deed.XX`, `publicdomain/zero/1.0/deed.XX`, `licenses/by/4.0/legalcode.XX`, `publicdomain/zero/1.0/legalcode.XX`. Take the exact names from the deeds. In each legal text check the anchors that the page uses: `s5`, `s2a1`, `s6c` (CC BY); `limitations`, `waiver` (CC0). Where one is missing, link to the English text and say so.
2. **ArcGIS Online.** Open a public item page in the language and read the names from the picture, not from the help page:
   `Chrome --headless=new --user-data-dir=NEW/prof --lang=XX --accept-lang=XX --window-size=1280,4200 --virtual-time-budget=25000 --screenshot=NEW/item.png "https://www.arcgis.com/home/item.html?id=899168c8feab4230a9f795ed07cdde7b"`
   Needed: "Overview", "Terms of use", "Acknowledgments". "Edit" and the guide's address come from Esri's help page.
3. **ArcGIS Hub.** Esri has this guide in Spanish and French: take "Manage", "Details", "Choose terms of use" and the address from there.
4. **CKAN.** `https://raw.githubusercontent.com/ckan/ckan/master/ckan/i18n/XX/LC_MESSAGES/ckan.po`: "Edit", "Manage", "License", "Description", "Update Dataset". The button on the data set page is "Manage"; the guide says "Edit". Name both.
5. **Socrata.** Keep the English names in quotation marks. Do not search again: the support site refuses automated requests.
6. **Law words.** One law or decree on open data of the country, for "open data", "open license", "agency", "reuse", and how it says "name the source".
7. **Local example.** Look first in `reuse/docs/sources.csv` (columns `country_codes`, `license`, `info_page`); the pilot searched portals for this and the answer was in that file. Open the page and check that it names the license with its version. If none does, keep the examples.
8. **Government license (035 to 037).** France has the Licence Ouverte 2.0, so for France the column can name a real one. For other countries: name one only if its official page says so.

Write `glossary.md` in the form of the pilot's: English, term, V (read on a page, with address) or C (our choice).

### 4. Two translations, blind to each other

Fill in `BRIEF.template.md` as `BRIEF.md`. Make `own/` and `astra/`, each with BRIEF.md, en.json, glossary.md and the English page as page.html. Write your own version before you read the other. Start the other with `./run.sh astra`. Only public page text goes to outside models.

### 5. Merge

- Put both beside each other, string by string. Where they differ in **meaning**, write a row in `choices.md` (table: string, difference, chosen, why). Leave taste out.
- `merge.py` holds the chosen text of each string: `s(name, where it came from, text)`. Replace every Portuguese text. Do not start from the Portuguese wording; it is a third language to the reader.
- `python3 merge.py && python3 build.py && python3 plain.py`. `build.py` stops when the English has changed, and names tags or brackets that do not fit.

### 6. Three checks at the same time, by agents that did not translate

Prompts A, B and C below. They read only `check/pt.txt`, which `plain.py` writes (the name is the same in every language; it holds the translation without the English).

### 7. Settle

Each finding is taken over, or refused with a reason in `choices.md`. Keep apart what is wording and what is content: content goes to the owner of the English page, not into one language. After the last change of a legal string: prompt A again, only for the changed strings.

### 8. Last proof

Prompt D, with both languages side by side. It includes the language check.

### 9. Technical checks

- `bun clicktest.mjs`: all copy buttons, "all passed".
- `./shots.sh`: pictures at 1280 and 360, and `out=` empty at 320, 360, 768, 1280. The menu must stay on one line at 360 px: use short words (the pilot took "Reúso" for "Reutilização").
- Every outside link once, one second apart. An ArcGIS item address answers 200 even for a wrong id, so look at the picture for a new one.
- `diff` of `site/license-request.html` with the English page: only the hreflang lines.
- Delete `prof/`.

### 10. Report

The new or risky strings with back translation, what the checks changed, what could not be verified, content points for the English page.

## Prompts

Replace {…}. Give each to a fresh agent. None may see the English, except D.

**A. Back translation**

> Translate {LANGUAGE} strings of a web page into English. Read only this file: {PATH}. Open no other file and look nothing up: the point is that you have not seen the original. Context: a page for road agencies about open licenses for their data.
> Translate each string literally enough that a reader without {LANGUAGE} sees exactly what it says: modal strength, who does what, conditions, limits, singular and plural. Do not smooth or repair. Where a sentence is ambiguous, add the second reading in square brackets marked "ALSO:". For 028a and 067 say whether the text presupposes that such a law exists, that none exists, or leaves it open. Then list certain language errors and wording that a native reader would stumble over; real findings only. Write no files.

Give it these strings: 021, 023, 024, 028a, 030, 033, 035, 039, 039a, 039b, 041, 063, 067, 069, 072, 075.

**B. Reader: GIS analyst** (write it in the language of the page)

> You are a GIS analyst at {ROAD AGENCY, COUNTRY}. You look after the road layers in ArcGIS Online and on the open data portal. You received a short email from a project that you do not know, with a link to a page. Read only this file: {PATH}. Open no other file, search nothing. Read like someone who has ten minutes and distrusts emails. Then report in English, quoting the text: 1. every sentence that sounds foreign, translated, or not like a colleague, with your wording; 2. everything unclear: where you would stop or do the wrong thing; 3. what makes you distrust the page or the sender, and what helps; 4. the two messages (069, 072) and the AI text (075): would you send them as they are? For each point: must fix, better, taste. Do not invent problems. Write no files.

**C. Reader: legal adviser** (write it in the language of the page)

> You are in the legal office of {ROAD AGENCY, COUNTRY}. A GIS analyst asks whether the agency may follow the advice of a web page. Read only this file: {PATH}. Open no other file, search nothing. Report in English, quoting the text: 1. every legal statement (license, credit, warranties, liability, commercial use, CC0, legal costs, an email does not replace it, taking the license back): what a lawyer of the country understands, whether it can be misread, is wrong in the legal language of the country, or says more or less than it should; better wording; 2. legal terms that sound translated or belong to another country; 3. anything that looks like legal advice or a promise, or that says or implies that a law of the country is enough or not enough; 4. what would make you advise against the page, and what is well done. Severity for each. Keep apart (a) wording and (b) content that every language version would have. Do not invent problems. Write no files.

**D. Last proof, both languages**

> Final proof of an English to {LANGUAGE, COUNTRY} web page before it goes out without a native reader. Read only {PATH to strings.json} (id, en, pt; "pt" holds the translation in every language). Known and intended, do not report: {LIST: local addresses, local example, "if there is one", greeting and signature in 069 and 072, positive reason in 072, official button names}. Look for: a condition, prohibition, limit or fact that is missing, added, weakened or strengthened; wrong links or numbers; spelling, agreement, punctuation, typography of {COUNTRY}; words of another country; two words for the same thing; changes in the form of address; sentences that a native reader would stumble over. Read every string of both languages, 075 line by line. Report a table: id, text, problem, correction, must fix or better. Real findings only. Write no files.

## Skip these: the pilot showed that they add little or nothing

- **A third full translation (Neon).** It settled few places by itself (018, 078) and had two wrong statements (the Creative Commons chooser is in Portuguese; the link in 062 goes to the data). The differences between the first two showed nearly all double readings.
- **A separate language check.** One certain error in 82 strings ("apoia" for "apoie"), and the GIS reader found the same one. It is now part of prompt D.
- **Back translation of the whole page.** It confirmed the simple strings and found nothing there. Do it for the 16 strings named under A.
- **A search across data portals** for the local example. See step 3, point 7.
- **Searching for Socrata's names** in another language.
- **Trusting one help page for a button name.** Esri's Portuguese help uses two names for one field; the live page settles it.

Do not skip: the two readers in a role. They found most of what changed the text (the request to the superior, requirements that read like a description, an implied statement about the law, "válidas", the missing "with these licenses"). And do not skip the second back translation after the last change of a legal string.

## Expected traps

- **Spanish:** "línea de crédito" is a loan ("reconocimiento" or "atribución" is Creative Commons' word, depends on the deed; "citar la fuente"); "política" is also politics; "responsabilidad" is also being in charge; road words differ by country ("carretera", "ruta", "vialidad"), and so do "computadora" and "ordenador". A text for all countries needs readers in the role of two countries.
- **French:** "ligne de crédit" is a loan ("mention de la source", "attribution"); "politique" is also politics; "responsabilité" as in Portuguese; "chantier" and "voirie" are not the same; France sets a space before : ; ? ! and uses « » where Canada does not in the same way. Button names in « » or in the quotation marks of the page: choose one.
- These two lists come from general knowledge, not from pages. Check each against the glossary sources.

## Strings that a native speaker should see first

021 (an email cannot replace the license), 028a (check first; same words in 067), 033 (CC0), 039 (liability), 039b (taking the license back), 041 (what cannot be included), 063 (opt-out, endorsement), 069 (request for approval), 072 (message to the portal manager), 075 (text for the AI).

## Record of the pilot

- First edition 01:42 to 02:01; three new strings 02:08 to 02:16; the paragraph on finality in 069 and this file 02:16 to 02:20.
- All readers and checkers were Claude, the same family as one translator and the one who merged. For the next language, give prompt C or D to another model.
- **Robots slip.** One loop read robots.txt and called the API of data portals in the same step. The seven portals named in step 3 got one search request each to a path that they forbid (dados.prefeitura.sp.gov.br forbids everything). Nothing from the answers is on the page. No further request goes to them.
- Homebrew's `node` does not start on this computer (library llhttp 9.4 is missing); `bun` runs the click test.
- In the click test the clipboard is a stand-in, so that the one of the computer is not touched.
