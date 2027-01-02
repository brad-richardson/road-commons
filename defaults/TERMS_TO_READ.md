# Terms a person has to read before the defaults go public

1,385 of the 3,780 rows hang on 61 sites whose terms are unclear, restrict reuse, or could not be read by a program. Most rows first. We publish numbers, sections, links and at most 15 words. The question at each site: may we, commercial use by others included? Write the answer into `reuse` in `law_sites.csv`.

| Rows | Place | Site | What it says today |
|---:|---|---|---|
| 98 | TR | [www.mevzuat.gov.tr](https://www.mevzuat.gov.tr/hakkimizda) | "Opened to everyone, free and without conditions"; the copyright notice its footer names has no link |
| 76 | GR | [api.et.gr](https://et.gr/ypiresia-api-gia-fek/) | free API, but the terms allow only personal, non-commercial use |
| 74 | PT | [ansr.pt](https://ansr.pt/termos-e-condicoes) | forbids reproduction without leave; the act there is a copy of the official gazette |
| 53 | CH | [www.fedlex.admin.ch](https://www.admin.ch/de/rechtliches) | the federal terms ask for written consent to reproduce anything |
| 47 | BE-VLG | [codex.vlaanderen.be](https://codex.vlaanderen.be/) | nothing found; offers open data of its own |
| 46 | MK | [portal.mdt.gov.mk](https://portal.mdt.gov.mk/robots.txt) | nothing found |
| 45 | XK | [www.kosovopolice.com](https://www.kosovopolice.com/) | nothing found |
| 43 | AL | [www.dpshtrr.al](https://www.dpshtrr.al/) | nothing found, only a privacy policy |
| 43 | HR | [narodne-novine.nn.hr](https://narodne-novine.nn.hr/data_access_hr.aspx) | welcomes programs (3 requests a second), claims copyright in its content |
| 43 | RS | [www.abs.gov.rs](https://www.abs.gov.rs/) | nothing found on the start page |
| 41 | LI | [www.gesetze.li](https://www.gesetze.li/) | nothing found |
| 40 | BA | [absrs.org](https://absrs.org/) | nothing found on the start page |
| 39 | CZ | [mze.gov.cz](https://mze.gov.cz/public/portal/mze/legislativa/ostatni/zakon-2000-361) | names only the act on access to information |
| 38 | LU | [legilux.public.lu](https://legilux.public.lu/) | **terms not read**: the page is empty for programs |
| 36 | LV | [likumi.lv](https://likumi.lv/par-mums/portala-lietosanas-noteikumi) | access is free and without charge; silent on reuse |
| 35 | EE | [www.riigiteataja.ee](https://www.riigiteataja.ee) | nothing found |
| 34 | DK | [www.retsinformation.dk](https://www.retsinformation.dk/) | **terms not read**: the page is empty for programs |
| 30 | IN | [www.pib.gov.in](https://www.pib.gov.in/content/137_2_CopyrightPolicy.aspx) | free reproduction, but the next sentence asks for permission |
| 29 | SK | [static.slov-lex.sk](https://www.slov-lex.sk/) | **terms not read**: the page is empty for programs |
| 26 | ZA | [www.kzntransport.gov.za](http://www.kzntransport.gov.za/reading_room/acts/national/NRTA%20Regs%20Part%201.pdf) | a private publisher's copy, "no part may be reproduced"; South African law frees official texts |
| 24 | HU | [kreszvaltozas.hu](https://kreszvaltozas.hu/jogi-nyilatkozat/) | speaks only of data protection and liability |
| 19 | CA-NB | [laws.gnb.ca](https://www2.gnb.ca/content/gnb/en/admin/disclaimer.html) | "for general public information"; the King's Printer's notice was not found |
| 16 | CA-NS | [novascotia.ca](https://www.novascotia.ca/copyright) | no commercial reproduction without a license |
| 15 | CA-NL | [www.assembly.nl.ca](https://www.assembly.nl.ca/CopyrightPrivacyStatement.aspx) | no commercial use without written approval |
| 9 | CA-NT | [gnwt.ca](https://www.justice.gov.nt.ca/en/legislation/) | non-commercial use only |

**Populous countries of 2026-12-24** (472 rows, 30 sites; not in the numbers above). Settled the same day, first by the copyright act, then by the site's words; quotes and addresses are in `law_sites.csv`.

- **In the public copy, 426 rows of 24 sites:** 19 sites `free_by_law` (Angola, China, Ethiopia, Indonesia, Kenya, Malaysia, Mexico and its states, Morocco, Peru, Russia, South Korea, Vietnam), InfoLEG in Argentina under CC BY 2.5, and four `unclear`. A person should look at those four: www.secretariasenado.gov.co (CO, 9) and the two Pakistani sites (nhmp.gov.pk 12, transport.punjab.gov.pk 11), where the act permits a reprint but does not remove copyright, and frsc.gov.ng (NG, 15), slides of an agency on a site without terms.
- **Held back, 46 rows of 6 sites.** They keep the mark `terms_not_read`, because that is what `check.py --public` leaves out, though their words were read. The law frees the text but the site or print forbids copying: lex.uz (UZ, 16), pdr.infotech.gov.ua (UA, 13; its agreement forbids extracting any data), www.tra.go.tz (TZ, 3). The law does not settle it and the owner reserves the rights: mrh.gov.gh (GH, 8), dotic.ir (IR, 5), bdlaws.minlaw.gov.bd (BD, 1).

**Fewer than 15 rows each** (76 rows): revisedacts.lawreform.ie (14), island.is (13), cdnbbsr.s3waas.gov.in (12), www.consellgeneral.ad (10), transport.py.gov.in (8), www.vegvesen.no (8), www.police.hu (6), nslegislature.ca (2), morth.gov.in (2), be.brussels (1).

**United States** (310 rows, 26 sites). The texts of statutes are free by the Supreme Court's ruling in Georgia v. Public.Resource.Org; what is open is the terms of the sites, and the agency pages. Most rows: downloads.leginfo.legislature.ca.gov (54), legislature.maine.gov (43), app.leg.wa.gov (37), sdlegislature.gov (36), pub.njleg.gov (25), portal.ct.gov (14), idot.illinois.gov (14), dot.ny.gov (12).

**Not a question of terms:** Bulgaria (77 rows) was read in prints of the commercial database Ciela, and 2 rows for Brussels in a republication by the Vias institute. These rows give the law itself as their source and quote nothing; somebody who reads the language should compare them with the gazette.
