# Where the three translations differ in meaning

Own = Claude Opus 5.6, Astra = gpt-6.3-astra, Neon = gemini-4-neon-high. Each worked without seeing the others (separate folders, same brief, same glossary). Differences of taste are not listed. The final words are in `strings.json`.

| String | Where the meaning differs | Chosen | Why |
|---|---|---|---|
| 016 what is listed | Own: terms "permitem a reutilização"; Astra, Neon: terms say that others may reuse | "se as condições de uso estiverem publicadas e disserem que outras pessoas podem reutilizá-lo" | The English asks for a page that says it, not only for a right that exists |
| 016 roads | Neon: "dados abertos viários"; Astra: "sobre as vias"; Own: "rodovias e vias urbanas" | Own | "Rodovias" alone would leave out city streets |
| 018 "your own license" | Own: "a licença e o crédito do seu órgão" (could mean a license written by the agency); Neon: "a licença escolhida" | Neon | Nobody should think that they must write a license |
| 020, 025 and others, "credit" | Own, Neon: "crédito"; Astra: "créditos" | "créditos" | The singular also means a loan; the plural is the usual word for naming a source |
| 021 "cannot replace" | Astra: "Não basta nos enviar um e-mail" (an email is not enough, so might be part of it) and "ter acesso à licença" (access, not check); Own, Neon: "não substitui" | "não substitui essa publicação", plus the reason in a second sentence | Keeps both parts: no replacement, and the license can be checked |
| 023 where the license may stand | Own, Neon: unclear which page links to which; Astra: two clear sentences | Astra's structure | The condition has three parts: other page, names the data set, linked from the data page |
| 031, 034, 037 who uses the license | Astra: these places "usam essa licença"; Own, Neon: "Usada, por exemplo, por" | "Usada, por exemplo, por", for 037 "nos dados da" | The license is on some of their data sets, not on all |
| 033 CC0 | Neon: "Sem condições, como domínio público" (CC0 is public domain); Own, Astra: "como no domínio público" (like it) | "como no domínio público" | The English compares, it does not equate |
| 035, 075 "your government's open license" | All: "do seu / nosso governo", which supposes that one exists | "do governo, se houver" | An AI assistant could otherwise invent one. Says nothing about whether Brazil has one |
| 038 liability | Neon: "Preocupação com responsabilidade?" (also "duty" in Portuguese); Own: "responsabilidade do órgão"; Astra: "responsabilidade por danos" | "E a responsabilidade por eventuais danos?" | "Responsabilidade" alone also means being in charge |
| 039 who offers the data | Astra, Neon: "você oferece", "sua responsabilidade"; Own: "o órgão oferece" | "o órgão" | The licensor is the agency, not the employee who reads the page. The English "you" covers both |
| 039 disclaimer | All: "exclusão de garantias", none wrote "isenção de responsabilidade" | same | CC BY limits liability, it does not remove it |
| 041 legal costs | Own: "pagar, sem limite, as despesas"; Neon: "arcar, sem limite, com os custos"; Astra: "sem limite de valor" | "sem limite de valor" | "Sem limite" alone could be about time |
| 042 chooser | Neon: said that the chooser is in Portuguese; Own, Astra: English | "(em inglês)" | Checked: the page called with pt-br still shows its text in English |
| 051 CKAN button | Neon: only "Editar"; Own, Astra: also "Gerenciar" | both | CKAN's current page template names the button "Manage" / "Gerenciar"; its guide says "Edit" |
| 057 Queensland | Astra: field is called "Licença"; Own, Neon: "License" | "License" | That portal is in English, so the reader will see "License" |
| 061, 077 GitHub issue | Own, Neon: "issue"; Astra: "solicitação" (a request) | "chamado ("issue")" | "Chamado" is the usual word for a ticket; the English word is on GitHub's button |
| 062 link | Neon: the link goes to the data; Own, Astra: to the page | "um link para a página" | The page is what they read and list |
| 063 "if you do not want that" | Astra: "Se você preferir" (loses the "not") | "Se o órgão não quiser participar" | Clear, and it is the agency that decides |
| 067, 075 "law, policy or contract" | Own: "lei, norma ou contrato" (no policy); Astra, Neon: "política" | "lei, norma, política ou contrato" | "Política" alone may be read as politics; "norma" covers internal rules |
| 075 what must be approved | Astra: "a escolha da licença"; Own, Neon: "isso" (choice and publication) | "isso" | The English says "approve this" |
| 078 not a government site | Own: "sem vínculo com governos" (no ties at all) | "Não é um site governamental" | The English says less than "no ties" |

## Example replaced

031: "Stonecrest, Georgia" became DER-SP, Volume Diário Médio das Rodovias (VDM), https://dadosabertos.sp.gov.br/dataset/volume-diario-medio-das-rodovias-vdm. Read on 2026-12-24: field "Licença", value "Creative Commons Attribution 4.0" with a link to https://creativecommons.org/licenses/by/4.0/; organization "Departamento de Estradas de Rodagem - DER". The server answered 502 once and 200 on the next try.

Ready for a second change, not made because one was asked for: 056, Rio de Janeiro street segments (ArcGIS), https://www.arcgis.com/home/item.html?id=899168c8feab4230a9f795ed07cdde7b, in place of Sioux Falls. Its Portuguese page shows CC BY 4.0 under "Termos de uso" and the credit under "Reconhecimentos".
`Trechos de logradouros do Rio de Janeiro (ArcGIS): a licença está em "Termos de uso" e os créditos, em "Reconhecimentos".`

## Shifts found by the checks, and how each was settled

Checks: back translation of the whole text, a second back translation of the changed strings by another agent, a GIS analyst of a DER, a legal adviser of a DER, a language check, a last proof with both languages side by side. None of them had translated.

| String | Found | Settled |
|---|---|---|
| 021 an email cannot replace it | Back translation: "does not replace that publication", correct but vague about what must be done | Second sentence now says that the license must be on the page, so that anyone who uses the data later can check it |
| 022 to 025 requirements | Present tense read as a description, not as a requirement | "deve" in each point |
| 025 whom to credit | "Quem recebe os créditos" could mean who receives money | "quem citar como fonte" |
| 030 number | "66 de 198" | "66 das 198 fontes" (one known list) |
| 033 CC0 | A fragment, unclear | "Qualquer pessoa pode usar os dados sem nenhuma condição, como no domínio público." |
| 037 | "na malha viária" could mean on the roads, not in the data | "nos dados da malha viária" |
| 039 liability | "o órgão não precisa" reads as advice to the agency | Impersonal: "não é preciso acrescentar uma cláusula própria". Limits and warranties unchanged: CC BY limits liability as far as the law permits, CC0 speaks only of warranties |
| 041 indemnity | "despesas jurídicas" is a translated term; the limit was loosely attached | "pagar, sem limite de valor, as despesas processuais e os honorários advocatícios do órgão". Slightly more exact than the English "legal costs" |
| 063 opt-out and endorsement | "Se você não quiser": the agency decides; "apoia" should be subjunctive | "Se o órgão não quiser participar"; "apoie" |
| 064, 027 three texts | "para encaminhar" is wrong for the text for the AI assistant | "três textos prontos para copiar" |
| 067, 075 policy | "política" alone is ambiguous | "política interna" |
| 069 request | No greeting; "publish this data set" sounded as if the data were not public yet | Greeting, signature, "publicar este conjunto de dados com uma licença que permita". The questions are the same |
| 072 reason | "sem a licença ... não tem como saber" can be read as "Brazilian law is not enough" | Said positively: with the license on the page, users know whether and how they may reuse the data |
| 075 legal questions | "Encaminhe" told the AI to forward them itself | "diga que devo consultar a nossa assessoria jurídica" |
| 079 | No subject | "Site e dados fornecidos no estado em que se encontram, sem garantias." ("Dados" alone, tried first, was narrower than the English) |

## Points about the content, not the translation (left as in the English)

The two readers in the role of a DER raised these. They need a decision on the English page first.

1. Nobody is named as responsible for the project, and there is no contact besides GitHub and the reply to the email. Both readers named this as the main reason for distrust.
2. Licenses cannot be withdrawn: now in step 1 of the English and the Portuguese page (039a, 039b). Since the third edition it is also in the request for approval (069).
3. The check for laws, policies and contracts: now at the start of step 1 (028a). The question whether the agency holds the rights is still not asked.
4. Share-alike licenses (ODbL, CC BY-SA) are not mentioned.
5. The page does not say what holds if a decree or the general terms of a portal already allow reuse.
6. "We use the file": some sources are services, not files.
7. CKAN: the license list may show no version; the page asks for one. The button is called "Manage" in the current template, while the guide says "Edit".
8. In 072, "use its license field" leaves out where the credit goes in other systems.
9. 039b: "may stop offering the data" is true of the licenses. A transparency law or a state rule may still oblige an agency to publish. Decided: the page stays as it is, because 028a asks to check this first.
10. 039b answers for CC BY and CC0 only, not for a government license.

## Second English edition: three new strings (24 December 2026)

They have the numbers 028a, 039a and 039b, so that all older numbers stay as they were.

| String | Where the three differ in meaning | Chosen | Why |
|---|---|---|---|
| 028a check first | Astra: "se alguma lei ... já define" (indicative); Neon, Own: "se há ... que (já) defina" (subjunctive) | "se há alguma lei ... que já defina" | The subjunctive says neither that there is such a rule nor that there is none. The back translators confirmed: left open. 067 now has the same words |
| 028a policy | Own: "norma" as well; Astra, Neon: only "política interna" | "norma, política interna" | A decree or an ordinance is a "norma" |
| 039a take back | Own: "revogar a licença depois?"; Astra, Neon: "revogar a licença?" | without "depois" | The English has no time in the question |
| 039b published data | Neon: "os dados já publicados" (by anyone); Own, Astra: "os dados que o órgão já publicou" | "que o órgão já publicou com elas" | Data published earlier without a license is not meant (found by the legal adviser) |
| 039b later editions | Own: "as próximas edições"; Astra, Neon: "edições posteriores" | "novas versões dos dados" | "Edição" is for books and for issuing rules (found by the legal adviser) |

Found by the checks: "continuam válidas" became "continuam valendo" (a lawyer reads "válido" as "lawful"); "pode deixar de oferecer os dados ou publicar" became two sentences, because "deixar de" could be read with both verbs; "contrato" became "contrato ou convênio" in 028a, 067 and 075; 067 begins with "Antes de enviar o pedido". In 075 the sentence on standard licenses was made easier to read.

Not taken over: "são irrevogáveis" as an extra statement (the English does not have it, and the "Não" with the link says the same), and "não impedem o órgão de" in place of "pode".

Links: `#s2a1` and `#s6c` exist in https://creativecommons.org/licenses/by/4.0/legalcode.pt, so both links go there. The CC0 text has no Portuguese version: the link goes to `legalcode.en#waiver`, marked "(em inglês)".

## Third English edition: a new paragraph in 069 (24 December 2026)

English: "Once the data is published, a license such as CC BY 4.0 or CC0 cannot be taken back for it."
Portuguese: "Depois que os dados forem publicados com uma licença como a CC BY 4.0 ou a CC0, ela não pode mais ser revogada para esses dados."

- "revogada" as in 039a; "publicados com uma licença" as in 039b ("publicou com elas"): the data set may already be public without a license.
- The next sentence began with "Se sim", which no longer followed the question. Now: "Se a publicação for aprovada, qual licença e qual versão devemos informar na página?"
- Blind back translation: the superior understands that the decision is permanent for the published data. No language error.
