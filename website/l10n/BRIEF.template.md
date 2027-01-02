# Translate one web page into {LANGUAGE AND COUNTRY}

Files here: `page.html` (the English page, for context), `en.json` (its strings, in page order), `glossary.md` (license names, official button names, terms with their sources).

The page is "For road agencies" of Road Commons, a site that collects open road data. A GIS analyst or an employee of a road agency in {COUNTRY, two or three names of agencies} reaches it from an email. It must read as if a colleague at such an agency had written it. A page that sounds translated loses their trust. No native speaker will check it.

## Rules

- {LANGUAGE} of today's public service in {COUNTRY}: plain, formal enough, short sentences. No loan translations, no words of {OTHER VARIANT, with three examples}, no bureaucratic padding.
- Address the reader as {FORM OF ADDRESS}, everywhere the same. The project speaks as "we".
- In 039, 039a, 039b and 063 "you" is the agency, which is the licensor, not the employee who reads: write "the agency".
- The legal meaning must not change: what a license permits, what it excludes, who must do what. Do not add promises, do not weaken or strengthen. Say nothing, and imply nothing, about whether a law of the country is enough, already decides, or does not decide.
- 022 to 025 are requirements: use "must", not a description in the present tense.
- 035 and 075, "your / our government's open license": add "if there is one".
- 028a and 067: leave open whether such a law, policy or contract exists. "Policy" must not read as "politics". Use the words that a public agency has for law, internal rule, contract, agreement between public bodies.
- 033: CC0 is compared with the public domain, not equated.
- 039: the disclaimer is an exclusion of warranties; CC BY limits the liability, it does not remove it. The word for liability must not read as "being in charge".
- 039b: valid only for data that the agency has published with these licenses; it may stop offering the data; new versions may have other terms. "Valid" must mean "still applies", not "lawful".
- 041: "legal costs" in the words of a lawyer of the country (court costs and lawyers' fees); "without a limit" is a limit on the amount.
- "Credit line" is a loan in many languages. Use the usual word for naming a source.
- 064 and 027: the three texts are "ready to copy". The third is for an AI assistant, nobody forwards it.
- Use the glossary. Words marked V come from official pages and stay as they are. Words marked C are a choice; if you have a better one, use it everywhere and say so in notes.md.
- Keep all HTML tags and links as they are. Change only these addresses: {LIST: deeds in 029 and 032, legal texts in 039 and 039b, Esri's guide in 045; only addresses and anchors that exist}. In the text to copy (020) the address stays https://creativecommons.org/licenses/by/4.0/
- Add "(in English)" in the language of the page to links whose target is in English.
- Translate the placeholders in [brackets] and keep the brackets. Keep the line breaks of the `pre` strings.
- 069 and 072 are work emails: add a greeting with [name] and a closing with [your name and department]. In 069 the data may already be public, so ask for "publish with a license that allows". In 072 say the reason positively (with the license on the page, users know whether and how they may reuse the data). 075 is a text that the reader gives to an AI assistant; it cannot forward questions, so: "tell me to ask our legal office". Every other fact, condition and prohibition stays in.
- 008 to 014 are menu words and a search field: short. 080 to 082 are what a copy button says after a click.

## Output, in this folder only

1. `translation.json`: a JSON list `[{"id": "...", "text": "..."}]` with all ids of en.json, in the same order. Valid JSON, UTF-8.
2. `notes.md`: up to 15 lines: strings where the English has two readings or where you were unsure, and what you chose.
