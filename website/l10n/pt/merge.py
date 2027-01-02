"""strings.json = en.json + the chosen Portuguese. 'from': o own, a Astra, n Neon, + reworked. Edit the Portuguese here."""
import json
G='https://github.com/brad-richardson/road-commons/issues'
I='https://www.arcgis.com/home/item.html?id='
T={}
def s(n,f,t):T[n]=(f,t)
d='O que a página de um conjunto de dados precisa informar para que outras pessoas possam reutilizar os dados, um texto pronto para copiar e onde publicá-lo.'
s(1,'o+a',d);s(2,'all','Para órgãos rodoviários | Road Commons');s(3,'all','Para órgãos rodoviários');s(4,'o+a',d)
s(5,'o','Uma placa de trânsito redonda com apenas uma pequena parte do aro preenchida. Abaixo dela, as placas de alguns países, várias delas em branco.')
s(6,'a n','Ir para o conteúdo');s(7,'all','Site');s(8,'all','Regiões');s(9,'all','Mapa');s(10,'all','Fontes');s(11,'+','Reúso');s(12,'all','Para órgãos')
s(13,'all','Buscar região ou fonte');s(14,'all','País, estado, cidade ou órgão');s(15,'all','Para órgãos rodoviários')
s(16,'o+a+n','O <a href="index.html">Road Commons</a> reúne em um só lugar dados abertos de órgãos públicos sobre rodovias e vias urbanas: limites de velocidade, volumes de tráfego, tipo de superfície, número de faixas e largura da pista.\n    Só incluímos um conjunto de dados se as condições de uso estiverem publicadas e disserem que outras pessoas podem reutilizá-lo.')
s(17,'o a','Bastam duas linhas');s(18,'n+','Inclua estas duas linhas na página pública dos dados, com a licença escolhida e os créditos do seu órgão:')
s(19,'all','Copiar');s(20,'a','Licença: Creative Commons Atribuição 4.0 Internacional (CC BY 4.0), https://creativecommons.org/licenses/by/4.0/\nCréditos: [nome do seu órgão]')
s(21,'o+n','Um e-mail para nós não substitui essa publicação. A licença precisa estar na página, para que qualquer pessoa que use os dados no futuro possa conferi-la.')
s(22,'all','O que a página precisa ter')
s(23,'a+','<b>Acesso público.</b> A licença deve estar na própria página dos dados ou em outra página que cite o conjunto de dados pelo nome. No segundo caso, a página dos dados deve ter um link para essa outra página. Ninguém deve precisar de login para ler a licença.')
s(24,'all','<b>Licença clara.</b> A página deve informar o nome e a versão da licença. Ou deve dizer, em linguagem simples, que qualquer pessoa pode copiar, modificar e distribuir os dados, inclusive para fins comerciais.')
s(25,'a','<b>Créditos.</b> A página deve informar quem citar como fonte.')
s(26,'all','Quatro passos');s(27,'a+','A decisão é de outra pessoa? Ou é outra pessoa que cuida do site? Temos <a href="#texts">três textos prontos para copiar</a>.')
s(28,'all','Escolha uma licença');s(29,'all','<a href="https://creativecommons.org/licenses/by/4.0/deed.pt-br">CC BY 4.0</a>')
s(30,'a+n','Qualquer pessoa pode usar os dados, desde que dê os créditos ao seu órgão. É a licença mais comum na nossa lista: 66 das 198 fontes.')
s(31,'example','Usada, por exemplo, pelo <a href="https://dadosabertos.sp.gov.br/dataset/volume-diario-medio-das-rodovias-vdm">DER-SP</a>, no volume diário médio das rodovias, e pelo <a href="'+I+'6fcba8618ae744949630da3ea12d90eb">Distrito de Colúmbia</a>, nos Estados Unidos.')
s(32,'all','<a href="https://creativecommons.org/publicdomain/zero/1.0/deed.pt-br">CC0 1.0</a>')
s(33,'o+a','Qualquer pessoa pode usar os dados sem nenhuma condição, como no domínio público.')
s(34,'o+','Usada, por exemplo, pela <a href="'+I+'6e5a095d5be94db2890af19df0d039c1">secretaria de transportes do Kentucky</a> e pela cidade de <a href="'+I+'bfb0c69b7e6d4a3e9efb6ad1a9441212">Columbus, em Ohio</a>, nos Estados Unidos.')
s(35,'all+','Licença aberta do governo, se houver')
s(36,'a+','Alguns governos têm licença própria, como <a href="https://www.ontario.ca/page/open-government-licence-ontario">a de Ontário</a>, no Canadá, e <a href="https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/">a do Reino Unido</a> (ambas em inglês).')
s(37,'o','Usadas, por exemplo, nos dados da <a href="'+I+'96ba82997d0c4de199c6c18995bf7cb5">malha viária de Ontário</a> e nos da <a href="'+I+'a849653f5f034cb6931887ff671d9fb0">National Highways</a>, na Inglaterra.')
s(38,'a+','E a responsabilidade por eventuais danos?')
s(39,'o+a','Uma licença padrão já traz a exclusão de garantias. Por isso, não é preciso acrescentar uma cláusula própria. Com a <a href="https://creativecommons.org/licenses/by/4.0/legalcode.pt#s5">CC BY 4.0</a>, o órgão oferece os dados no estado em que se encontram, sem garantias, e sua responsabilidade é limitada na medida permitida por lei. Com a <a href="https://creativecommons.org/publicdomain/zero/1.0/legalcode.en#limitations">CC0</a> (em inglês), o órgão oferece os dados no estado em que se encontram, sem garantias.')
s(40,'all','O que não podemos incluir')
s(41,'n+a','Dados cujas condições proíbam o uso comercial ou a modificação. Também não podemos incluir dados cujas condições obriguem o usuário a pagar, sem limite de valor, as despesas processuais e os honorários advocatícios do órgão.')
s(42,'o+n','Para saber mais, veja o <a href="https://creativecommons.org/chooser/">seletor de licenças da Creative Commons</a> (em inglês) e a <a href="https://resources.data.gov/open-licenses/">lista de licenças abertas para dados</a> do governo dos Estados Unidos (em inglês), feita para os órgãos federais daquele país. Esta página não constitui orientação jurídica.')
s(43,'o a','Publique a licença na página dos dados');s(44,'all','ArcGIS Online')
s(45,'o+n','Abra a página do item. Na guia "Visão Geral", clique em "Editar" ao lado de "Termos de uso" e informe a licença. Faça o mesmo ao lado de "Reconhecimentos" para informar os créditos. <a href="https://doc.arcgis.com/pt-br/arcgis-online/manage-data/configure-item-details.htm">Ajuda da Esri</a>')
s(46,'all','ArcGIS Hub');s(47,'o','Clique em "Manage" ao lado do item e depois em "Details". Escolha a licença em "Choose terms of use". <a href="https://doc.esri.com/en/arcgis-hub/latest/build/manage-content-items.html">Ajuda da Esri</a> (em inglês)')
s(48,'all','Socrata (Tyler Data &amp; Insights)')
s(49,'o','Na página do conjunto de dados, clique em "Edit" e depois em "Edit Dataset Metadata". Preencha "Licensing &amp; Attribution". Clique em "Save" e depois em "Update" para publicar. <a href="https://support.socrata.com/hc/en-us/articles/202949888-Edit-dataset-metadata">Ajuda da Tyler</a> e <a href="https://support.socrata.com/hc/en-us/articles/115016067067-Using-the-Data-Insights-Data-Management-Experience">lista de todos os campos</a> (ambas em inglês)')
s(50,'all','CKAN');s(51,'o+a','Na página do conjunto de dados, clique em "Editar" (em alguns portais, "Gerenciar"). Escolha a licença na lista "Licença" e inclua os créditos no campo "Descrição". Clique em "Atualizar conjunto de dados". <a href="https://docs.ckan.org/en/2.12/user-guide.html">Manual do CKAN</a> (em inglês)')
s(52,'o a','Site do próprio órgão');s(53,'o a','Coloque o texto ao lado do link para baixar os dados.')
s(54,'a+','Alguns nomes de campos e botões podem ser diferentes no seu portal.');s(55,'o','Duas páginas que servem de exemplo:')
s(56,'o','<a href="'+I+'b169d6ec2d8947f9a18f8a7977cf8d28">Contagens de tráfego de Sioux Falls, na Dakota do Sul, nos Estados Unidos</a> (ArcGIS): a licença está em "Termos de uso" e os créditos, em "Reconhecimentos".')
s(57,'o+n','<a href="https://www.data.qld.gov.au/dataset/5d74e022-a302-4f40-a594-f1840c92f671">Contagens de tráfego de Queensland, na Austrália</a> (CKAN, em inglês): a licença está em "License" e o nome do órgão aparece acima.')
s(58,'o n','Confira como visitante');s(59,'a','Abra a página em uma janela anônima do navegador, sem fazer login. A licença e os créditos devem estar visíveis.')
s(60,'n','Avise-nos');s(61,'+','<a href="'+G+'">Abra um chamado ("issue") no GitHub</a> ou, se você recebeu um e-mail nosso, responda a ele.')
s(62,'o','<b>O que acontece depois:</b> lemos a página, incluímos os dados na nossa lista com a licença e os créditos informados e colocamos um link para a página. Usamos o arquivo que o órgão já publica.')
s(63,'n+a','Se o órgão não quiser participar, os dados ficam de fora. A inclusão na lista não significa que o órgão apoie este projeto.')
s(64,'+','Três textos prontos para copiar');s(65,'all','Preencha os trechos entre [colchetes].')
s(66,'a+','Se a decisão for de outra pessoa: um pedido para quem aprova a licença')
s(67,'o+a','Antes de enviar o pedido, verifique se há alguma lei, norma, política interna, contrato ou convênio que já defina as condições de uso dos dados.')
s(68,'all','Copiar');s(69,'a+n+','Olá, [nome],\n\nPodemos publicar este conjunto de dados com uma licença que permita a qualquer pessoa copiar, modificar e compartilhar os dados, inclusive para fins comerciais? [nome do conjunto de dados, link]\n\nDepois que os dados forem publicados com uma licença como a CC BY 4.0 ou a CC0, ela não pode mais ser revogada para esses dados.\n\nSe a publicação for aprovada, qual licença e qual versão devemos informar na página? Você pode me enviar o link da licença e o texto exato dos créditos?\n\nAgradeço desde já.\n[seu nome e setor]')
s(70,'o','Se outra pessoa cuidar do site: uma mensagem para quem administra o geoportal do órgão')
s(71,'all','Copiar');s(72,'o+a+n','Olá, [nome],\n\nVocê pode incluir uma licença na página pública deste conjunto de dados? [nome do conjunto de dados, link]\n\nLicença: [nome e versão da licença, link para o texto]\nCréditos: [nome do seu órgão]\nOnde incluir: no ArcGIS Online, na guia "Visão Geral" da página do item, clique em "Editar" ao lado de "Termos de uso" para a licença e ao lado de "Reconhecimentos" para os créditos. Em outro sistema, use o campo de licença.\nMotivo: com a licença na página, quem acessa os dados sabe se pode reutilizá-los e em que condições.\nAprovado por: [nome ou setor, data]\n\nDepois, abra a página em uma janela anônima do navegador, sem fazer login, e confira se a licença e os créditos aparecem.\n\nAgradeço desde já.\n[seu nome e setor]')
s(73,'o','Se você não souber por onde começar: um texto para um assistente de IA orientar você')
s(74,'all','Copiar');s(75,'o+a','''Trabalho em um órgão público. Queremos incluir uma licença na página pública de um conjunto de dados, para que qualquer pessoa saiba como pode reutilizar os dados. Oriente-me passo a passo e aguarde minha resposta depois de cada etapa.

Página dos dados: [link]
Órgão e local: [nome do órgão, estado ou país]

- Identifique o sistema usado na página. Se não conseguir abrir a página ou identificar o sistema, pergunte o que aparece na minha tela.
- Ajude-me a escolher uma licença. Primeiro, pergunte se alguma lei, norma, política interna, contrato ou convênio já define quais licenças podemos usar. Depois, explique em linguagem simples as que são permitidas. Dê preferência a uma licença padrão (como a CC BY 4.0, a CC0 1.0 ou a licença aberta do nosso governo, se houver), em vez de criar cláusulas próprias. As licenças padrão já informam que os dados são fornecidos sem garantias.
- Diga quem normalmente precisa aprovar isso em um órgão como o nosso e ajude-me a fazer o pedido. Só continue quando eu disser que foi aprovado.
- Mostre onde clicar, passo a passo, para incluir na página os créditos e a licença, com versão e link. Consulte a documentação atual do fornecedor do sistema e envie o link. Se não tiver certeza do nome de um botão, avise.
- No fim, mostre como conferir o resultado como visitante, sem fazer login: abrir a página em uma janela anônima do navegador e procurar a licença, o link dela e os créditos.

Não invente licenças, normas nem fontes. Não diga que algo foi aprovado se eu não tiver confirmado isso. Não peça senhas nem outros dados de acesso. Se surgir uma dúvida jurídica, diga que devo consultar a nossa assessoria jurídica.''')
s(76,'o+a','Veja <a href="index.html#regions">as regiões cobertas</a>, <a href="index.html#sources">as fontes já incluídas</a> ou <a href="use.html">o que os usuários podem fazer com os dados</a> (páginas em inglês).')
s(77,'+','Para dúvidas, correções ou sugestões, <a href="'+G+'">abra um chamado ("issue") no GitHub</a> (público, exige conta gratuita).')
s(78,'n','Projeto independente. Não é um site governamental.')
s(79,'+','<a href="credits.html#no-warranty">Site e dados fornecidos no estado em que se encontram, sem garantias.</a>')
s(80,'all','Copiado');s(81,'o+','Texto selecionado. Agora, copie.');s(82,'all','Copiar')
# added on 24 December 2026 with the second English edition; the letter keeps all older numbers as they were
s('028a','n+a+o','Primeiro, verifique se há alguma lei, norma, política interna, contrato ou convênio que já defina as condições de uso dos dados.')
s('039a','a n','O órgão pode revogar a licença?')
s('039b','a+n','Não. A <a href="https://creativecommons.org/licenses/by/4.0/legalcode.pt#s2a1">CC BY 4.0</a> e a <a href="https://creativecommons.org/publicdomain/zero/1.0/legalcode.en#waiver">CC0</a> (em inglês) continuam valendo para os dados que o órgão já publicou com elas. Mas o órgão pode <a href="https://creativecommons.org/licenses/by/4.0/legalcode.pt#s6c">deixar de oferecer os dados</a>. Também pode publicar novas versões dos dados com outras condições de uso.')
# numbers are fixed names; the place on the page is the order of this list, and en.json gives the English in the same order
key=lambda k:k if isinstance(k,str) else f'{k:03d}'
rows=sorted((key(k),*v) for k,v in T.items())
en=json.load(open('en.json'));assert len(rows)==len(en),(len(rows),len(en))
json.dump([{'id':k+'-'+r['id'].split('-',1)[1],'en':r['en'],'pt':p,'from':f} for (k,f,p),r in zip(rows,en)],open('strings.json','w'),ensure_ascii=False,indent=1)
