"""Country names and calling-code options, with conservative matching.

Country names: Unicode CLDR territory data, via ICU Intl.DisplayNames
(en, fr, de, es, pt, it, nl, ja, zh, zh-Hant); ISO 3166 alpha-2/alpha-3.
Source: https://github.com/unicode-org/cldr (Unicode License v3).
Calling codes: factual territory/countryCode pairs from libphonenumber v9.0.45
https://github.com/google/libphonenumber/blob/v9.0.45/resources/PhoneNumberMetadata.xml
(Apache-2.0). No library code is copied.
"""
from __future__ import annotations

import re
import unicodedata


# CLDR data copyright © Unicode, Inc. Unicode License v3:
# https://www.unicode.org/license.txt
# libphonenumber metadata copyright Google LLC; Apache License 2.0:
# https://www.apache.org/licenses/LICENSE-2.0
# Each row is ISO2|ISO3|calling code|unique display names.
_DATA = """
AD|AND|376|Andorra|Andorre|アンドラ|安道尔|安道爾
AE|ARE|971|United Arab Emirates|Émirats arabes unis|Vereinigte Arabische Emirate|Emiratos Árabes Unidos|Emirados Árabes Unidos|Emirati Arabi Uniti|Verenigde Arabische Emiraten|アラブ首長国連邦|阿拉伯联合酋长国|阿拉伯聯合大公國
AF|AFG|93|Afghanistan|Afganistán|Afeganistão|アフガニスタン|阿富汗
AG|ATG|1|Antigua & Barbuda|Antigua-et-Barbuda|Antigua und Barbuda|Antigua y Barbuda|Antígua e Barbuda|Antigua e Barbuda|Antigua en Barbuda|アンティグア・バーブーダ|安提瓜和巴布达|安地卡及巴布達
AI|AIA|1|Anguilla|Anguila|アンギラ|安圭拉|安奎拉
AL|ALB|355|Albania|Albanie|Albanien|Albânia|Albanië|アルバニア|阿尔巴尼亚|阿爾巴尼亞
AM|ARM|374|Armenia|Arménie|Armenien|Armênia|Armenië|アルメニア|亚美尼亚|亞美尼亞
AO|AGO|244|Angola|アンゴラ|安哥拉
AQ|ATA||Antarctica|Antarctique|Antarktis|Antártida|Antartide|南極|南极洲|南極洲
AR|ARG|54|Argentina|Argentine|Argentinien|Argentinië|アルゼンチン|阿根廷
AS|ASM|1|American Samoa|Samoa américaines|Amerikanisch-Samoa|Samoa Americana|Samoa Americane|Amerikaans-Samoa|米領サモア|美属萨摩亚|美屬薩摩亞
AT|AUT|43|Austria|Autriche|Österreich|Áustria|Oostenrijk|オーストリア|奥地利|奧地利
AU|AUS|61|Australia|Australie|Australien|Austrália|Australië|オーストラリア|澳大利亚|澳洲
AW|ABW|297|Aruba|アルバ|阿鲁巴|荷屬阿魯巴
AX|ALA|358|Åland Islands|Îles Åland|Ålandinseln|Islas Aland|Ilhas Aland|Isole Åland|Åland|オーランド諸島|奥兰群岛|奧蘭群島
AZ|AZE|994|Azerbaijan|Azerbaïdjan|Aserbaidschan|Azerbaiyán|Azerbaijão|Azerbaigian|Azerbeidzjan|アゼルバイジャン|阿塞拜疆|亞塞拜然
BA|BIH|387|Bosnia & Herzegovina|Bosnie-Herzégovine|Bosnien und Herzegowina|Bosnia y Herzegovina|Bósnia e Herzegovina|Bosnia ed Erzegovina|Bosnië en Herzegovina|ボスニア・ヘルツェゴビナ|波斯尼亚和黑塞哥维那|波士尼亞與赫塞哥維納
BB|BRB|1|Barbados|Barbade|バルバドス|巴巴多斯|巴貝多
BD|BGD|880|Bangladesh|Bangladesch|Bangladés|バングラデシュ|孟加拉国|孟加拉
BE|BEL|32|Belgium|Belgique|Belgien|Bélgica|Belgio|België|ベルギー|比利时|比利時
BF|BFA|226|Burkina Faso|Burquina Faso|ブルキナファソ|布基纳法索|布吉納法索
BG|BGR|359|Bulgaria|Bulgarie|Bulgarien|Bulgária|Bulgarije|ブルガリア|保加利亚|保加利亞
BH|BHR|973|Bahrain|Bahreïn|Baréin|Barein|Bahrein|バーレーン|巴林
BI|BDI|257|Burundi|ブルンジ|布隆迪|蒲隆地
BJ|BEN|229|Benin|Bénin|Benín|ベナン|贝宁|貝南
BL|BLM|590|St. Barthélemy|Saint-Barthélemy|San Bartolomé|São Bartolomeu|サン・バルテルミー|圣巴泰勒米|聖巴瑟米
BM|BMU|1|Bermuda|Bermudes|Bermudas|バミューダ|百慕大|百慕達
BN|BRN|673|Brunei|Brunei Darussalam|Brunéi|ブルネイ|文莱|汶萊
BO|BOL|591|Bolivia|Bolivie|Bolivien|Bolívia|ボリビア|玻利维亚|玻利維亞
BQ|BES|599|Caribbean Netherlands|Pays-Bas caribéens|Karibische Niederlande|Caribe neerlandés|Países Baixos Caribenhos|Caraibi Olandesi|Caribisch Nederland|オランダ領カリブ|荷属加勒比区|荷蘭加勒比區
BR|BRA|55|Brazil|Brésil|Brasilien|Brasil|Brasile|Brazilië|ブラジル|巴西
BS|BHS|1|Bahamas|Bahama’s|バハマ|巴哈马|巴哈馬
BT|BTN|975|Bhutan|Bhoutan|Bután|Butão|ブータン|不丹
BV|BVT||Bouvet Island|Île Bouvet|Bouvetinsel|Isla Bouvet|Ilha Bouvet|Isola Bouvet|Bouveteiland|ブーベ島|布韦岛|布威島
BW|BWA|267|Botswana|Botsuana|ボツワナ|博茨瓦纳|波札那
BY|BLR|375|Belarus|Biélorussie|Bielorrusia|Bielorrússia|Bielorussia|ベラルーシ|白俄罗斯|白俄羅斯
BZ|BLZ|501|Belize|Belice|ベリーズ|伯利兹|貝里斯
CA|CAN|1|Canada|Kanada|Canadá|カナダ|加拿大
CC|CCK|61|Cocos (Keeling) Islands|Îles Cocos|Kokosinseln|Islas Cocos|Ilhas Cocos (Keeling)|Isole Cocos (Keeling)|Cocoseilanden|ココス(キーリング)諸島|科科斯（基林）群岛|科克斯（基靈）群島
CD|COD|243|Congo - Kinshasa|Congo-Kinshasa|Kongo-Kinshasa|República Democrática del Congo|コンゴ民主共和国(キンシャサ)|刚果（金）|剛果（金夏沙）
CF|CAF|236|Central African Republic|République centrafricaine|Zentralafrikanische Republik|República Centroafricana|República Centro-Africana|Repubblica Centrafricana|Centraal-Afrikaanse Republiek|中央アフリカ共和国|中非共和国|中非共和國
CG|COG|242|Congo - Brazzaville|Congo-Brazzaville|Kongo-Brazzaville|Congo|República do Congo|コンゴ共和国(ブラザビル)|刚果（布）|剛果（布拉薩）
CH|CHE|41|Switzerland|Suisse|Schweiz|Suiza|Suíça|Svizzera|Zwitserland|スイス|瑞士
CI|CIV|225|Côte d’Ivoire|Costa do Marfim|Costa d’Avorio|Ivoorkust|コートジボワール|科特迪瓦|象牙海岸
CK|COK|682|Cook Islands|Îles Cook|Cookinseln|Islas Cook|Ilhas Cook|Isole Cook|Cookeilanden|クック諸島|库克群岛|庫克群島
CL|CHL|56|Chile|Chili|Cile|チリ|智利
CM|CMR|237|Cameroon|Cameroun|Kamerun|Camerún|Camarões|Camerun|Kameroen|カメルーン|喀麦隆|喀麥隆
CN|CHN|86|China|Chine|Cina|中国|中國
CO|COL|57|Colombia|Colombie|Kolumbien|Colômbia|コロンビア|哥伦比亚|哥倫比亞
CR|CRI|506|Costa Rica|コスタリカ|哥斯达黎加|哥斯大黎加
CU|CUB|53|Cuba|Kuba|キューバ|古巴
CV|CPV|238|Cape Verde|Cap-Vert|Cabo Verde|Capo Verde|Kaapverdië|カーボベルデ|佛得角|維德角
CW|CUW|599|Curaçao|Curazao|キュラソー|库拉索|庫拉索
CX|CXR|61|Christmas Island|Île Christmas|Weihnachtsinsel|Isla de Navidad|Ilha Christmas|Isola Christmas|Christmaseiland|クリスマス島|圣诞岛|聖誕島
CY|CYP|357|Cyprus|Chypre|Zypern|Chipre|Cipro|キプロス|塞浦路斯|賽普勒斯
CZ|CZE|420|Czechia|Tchéquie|Tschechien|Chequia|Tchéquia|Cechia|Tsjechië|チェコ|捷克
DE|DEU|49|Germany|Allemagne|Deutschland|Alemania|Alemanha|Germania|Duitsland|ドイツ|德国|德國
DJ|DJI|253|Djibouti|Dschibuti|Yibuti|Djibuti|Gibuti|ジブチ|吉布提|吉布地
DK|DNK|45|Denmark|Danemark|Dänemark|Dinamarca|Danimarca|Denemarken|デンマーク|丹麦|丹麥
DM|DMA|1|Dominica|Dominique|ドミニカ国|多米尼克
DO|DOM|1|Dominican Republic|République dominicaine|Dominikanische Republik|República Dominicana|Repubblica Dominicana|Dominicaanse Republiek|ドミニカ共和国|多米尼加共和国|多明尼加共和國
DZ|DZA|213|Algeria|Algérie|Algerien|Argelia|Argélia|Algerije|アルジェリア|阿尔及利亚|阿爾及利亞
EC|ECU|593|Ecuador|Équateur|Equador|エクアドル|厄瓜多尔|厄瓜多
EE|EST|372|Estonia|Estonie|Estland|Estônia|エストニア|爱沙尼亚|愛沙尼亞
EG|EGY|20|Egypt|Égypte|Ägypten|Egipto|Egito|Egitto|Egypte|エジプト|埃及
EH|ESH|212|Western Sahara|Sahara occidental|Westsahara|Sáhara Occidental|Saara Ocidental|Sahara Occidentale|Westelijke Sahara|西サハラ|西撒哈拉
ER|ERI|291|Eritrea|Érythrée|Eritreia|エリトリア|厄立特里亚|厄利垂亞
ES|ESP|34|Spain|Espagne|Spanien|España|Espanha|Spagna|Spanje|スペイン|西班牙
ET|ETH|251|Ethiopia|Éthiopie|Äthiopien|Etiopía|Etiópia|Etiopia|Ethiopië|エチオピア|埃塞俄比亚|衣索比亞
FI|FIN|358|Finland|Finlande|Finnland|Finlandia|Finlândia|フィンランド|芬兰|芬蘭
FJ|FJI|679|Fiji|Fidji|Fidschi|Fiyi|Figi|フィジー|斐济|斐濟
FK|FLK|500|Falkland Islands (Islas Malvinas)|Îles Malouines (Îles Falkland)|Falklandinseln (Malwinen)|Islas Malvinas (Islas Falkland)|Ilhas Malvinas (Ilhas Falkland)|Isole Falkland (Isole Malvine)|Falklandeilanden (Islas Malvinas)|フォークランド諸島 (マルビーナス諸島)|福克兰群岛（马尔维纳斯群岛）|福克蘭群島（馬爾維納斯群島）
FM|FSM|691|Micronesia|Micronésie|Mikronesien|Micronésia|ミクロネシア連邦|密克罗尼西亚|密克羅尼西亞
FO|FRO|298|Faroe Islands|Îles Féroé|Färöer|Islas Feroe|Ilhas Faroé|Isole Fær Øer|Faeröer|フェロー諸島|法罗群岛|法羅群島
FR|FRA|33|France|Frankreich|Francia|França|Frankrijk|フランス|法国|法國
GA|GAB|241|Gabon|Gabun|Gabón|Gabão|ガボン|加蓬|加彭
GB|GBR|44|United Kingdom|Royaume-Uni|Vereinigtes Königreich|Reino Unido|Regno Unito|Verenigd Koninkrijk|イギリス|英国|英國
GD|GRD|1|Grenada|Grenade|Granada|グレナダ|格林纳达|格瑞那達
GE|GEO|995|Georgia|Géorgie|Georgien|Geórgia|Georgië|ジョージア|格鲁吉亚|喬治亞
GF|GUF|594|French Guiana|Guyane française|Französisch-Guayana|Guayana Francesa|Guiana Francesa|Guyana Francese|Frans-Guyana|仏領ギアナ|法属圭亚那|法屬圭亞那
GG|GGY|44|Guernsey|Guernesey|ガーンジー|根西岛|根息
GH|GHA|233|Ghana|Gana|ガーナ|加纳|迦納
GI|GIB|350|Gibraltar|Gibilterra|ジブラルタル|直布罗陀|直布羅陀
GL|GRL|299|Greenland|Groenland|Grönland|Groenlandia|Groenlândia|グリーンランド|格陵兰|格陵蘭
GM|GMB|220|Gambia|Gambie|Gâmbia|ガンビア|冈比亚|甘比亞
GN|GIN|224|Guinea|Guinée|Guiné|Guinee|ギニア|几内亚|幾內亞
GP|GLP|590|Guadeloupe|Guadalupe|Guadalupa|グアドループ|瓜德罗普|瓜地洛普
GQ|GNQ|240|Equatorial Guinea|Guinée équatoriale|Äquatorialguinea|Guinea Ecuatorial|Guiné Equatorial|Guinea Equatoriale|Equatoriaal-Guinea|赤道ギニア|赤道几内亚|赤道幾內亞
GR|GRC|30|Greece|Grèce|Griechenland|Grecia|Grécia|Griekenland|ギリシャ|希腊|希臘
GS|SGS||South Georgia & South Sandwich Islands|Géorgie du Sud-et-les Îles Sandwich du Sud|Südgeorgien und die Südlichen Sandwichinseln|Islas Georgia del Sur y Sandwich del Sur|Ilhas Geórgia do Sul e Sandwich do Sul|Georgia del Sud e Sandwich Australi|Zuid-Georgia en Zuidelijke Sandwicheilanden|サウスジョージア・サウスサンドウィッチ諸島|南乔治亚和南桑威奇群岛|南喬治亞與南三明治群島
GT|GTM|502|Guatemala|グアテマラ|危地马拉|瓜地馬拉
GU|GUM|1|Guam|グアム|关岛|關島
GW|GNB|245|Guinea-Bissau|Guinée-Bissau|Guinea-Bisáu|Guiné-Bissau|Guinee-Bissau|ギニアビサウ|几内亚比绍|幾內亞比索
GY|GUY|592|Guyana|Guiana|ガイアナ|圭亚那|蓋亞那
HK|HKG|852|Hong Kong|Hongkong|香港
HM|HMD||Heard & McDonald Islands|Îles Heard-et-MacDonald|Heard und McDonaldinseln|Islas Heard y McDonald|Ilhas Heard e McDonald|Isole Heard e McDonald|Heard en McDonaldeilanden|ハード島・マクドナルド諸島|赫德岛和麦克唐纳群岛|赫德島及麥唐納群島
HN|HND|504|Honduras|ホンジュラス|洪都拉斯|宏都拉斯
HR|HRV|385|Croatia|Croatie|Kroatien|Croacia|Croácia|Croazia|Kroatië|クロアチア|克罗地亚|克羅埃西亞
HT|HTI|509|Haiti|Haïti|Haití|ハイチ|海地
HU|HUN|36|Hungary|Hongrie|Ungarn|Hungría|Hungria|Ungheria|Hongarije|ハンガリー|匈牙利
ID|IDN|62|Indonesia|Indonésie|Indonesien|Indonésia|Indonesië|インドネシア|印度尼西亚|印尼
IE|IRL|353|Ireland|Irlande|Irland|Irlanda|Ierland|アイルランド|爱尔兰|愛爾蘭
IL|ISR|972|Israel|Israël|Israele|イスラエル|以色列
IM|IMN|44|Isle of Man|Île de Man|Isla de Man|Ilha de Man|Isola di Man|マン島|马恩岛|曼島
IN|IND|91|India|Inde|Indien|Índia|インド|印度
IO|IOT|246|British Indian Ocean Territory|Territoire britannique de l’océan Indien|Britisches Territorium im Indischen Ozean|Territorio Británico del Océano Índico|Território Britânico do Oceano Índico|Territorio Britannico dell’Oceano Indiano|Brits Indische Oceaanterritorium|英領インド洋地域|英属印度洋领地|英屬印度洋領地
IQ|IRQ|964|Iraq|Irak|Iraque|イラク|伊拉克
IR|IRN|98|Iran|Irán|Irã|イラン|伊朗
IS|ISL|354|Iceland|Islande|Island|Islandia|Islândia|Islanda|IJsland|アイスランド|冰岛|冰島
IT|ITA|39|Italy|Italie|Italien|Italia|Itália|Italië|イタリア|意大利|義大利
JE|JEY|44|Jersey|ジャージー|泽西岛|澤西島
JM|JAM|1|Jamaica|Jamaïque|Jamaika|Giamaica|ジャマイカ|牙买加|牙買加
JO|JOR|962|Jordan|Jordanie|Jordanien|Jordania|Jordânia|Giordania|Jordanië|ヨルダン|约旦|約旦
JP|JPN|81|Japan|Japon|Japón|Japão|Giappone|日本
KE|KEN|254|Kenya|Kenia|Quênia|ケニア|肯尼亚|肯亞
KG|KGZ|996|Kyrgyzstan|Kirghizstan|Kirgisistan|Kirguistán|Quirguistão|Kirghizistan|Kirgizië|キルギス|吉尔吉斯斯坦|吉爾吉斯
KH|KHM|855|Cambodia|Cambodge|Kambodscha|Camboya|Camboja|Cambogia|Cambodja|カンボジア|柬埔寨
KI|KIR|686|Kiribati|Quiribati|キリバス|基里巴斯|吉里巴斯
KM|COM|269|Comoros|Comores|Komoren|Comoras|Comore|Comoren|コモロ|科摩罗|葛摩
KN|KNA|1|St. Kitts & Nevis|Saint-Christophe-et-Niévès|St. Kitts und Nevis|San Cristóbal y Nieves|São Cristóvão e Névis|Saint Kitts e Nevis|Saint Kitts en Nevis|セントクリストファー・ネーヴィス|圣基茨和尼维斯|聖克里斯多福及尼維斯
KP|PRK|850|North Korea|Corée du Nord|Nordkorea|Corea del Norte|Coreia do Norte|Corea del Nord|Noord-Korea|北朝鮮|朝鲜|北韓
KR|KOR|82|South Korea|Corée du Sud|Südkorea|Corea del Sur|Coreia do Sul|Corea del Sud|Zuid-Korea|韓国|韩国|南韓
KW|KWT|965|Kuwait|Koweït|Koeweit|クウェート|科威特
KY|CYM|1|Cayman Islands|Îles Caïmans|Kaimaninseln|Islas Caimán|Ilhas Cayman|Isole Cayman|Kaaimaneilanden|ケイマン諸島|开曼群岛|開曼群島
KZ|KAZ|7|Kazakhstan|Kasachstan|Kazajistán|Cazaquistão|Kazakistan|Kazachstan|カザフスタン|哈萨克斯坦|哈薩克
LA|LAO|856|Laos|ラオス|老挝|寮國
LB|LBN|961|Lebanon|Liban|Libanon|Líbano|Libano|レバノン|黎巴嫩
LC|LCA|1|St. Lucia|Sainte-Lucie|Santa Lucía|Santa Lúcia|Saint Lucia|セントルシア|圣卢西亚|聖露西亞
LI|LIE|423|Liechtenstein|リヒテンシュタイン|列支敦士登|列支敦斯登
LK|LKA|94|Sri Lanka|スリランカ|斯里兰卡|斯里蘭卡
LR|LBR|231|Liberia|Libéria|リベリア|利比里亚|賴比瑞亞
LS|LSO|266|Lesotho|Lesoto|レソト|莱索托|賴索托
LT|LTU|370|Lithuania|Lituanie|Litauen|Lituania|Lituânia|Litouwen|リトアニア|立陶宛
LU|LUX|352|Luxembourg|Luxemburg|Luxemburgo|Lussemburgo|ルクセンブルク|卢森堡|盧森堡
LV|LVA|371|Latvia|Lettonie|Lettland|Letonia|Letônia|Lettonia|Letland|ラトビア|拉脱维亚|拉脫維亞
LY|LBY|218|Libya|Libye|Libyen|Libia|Líbia|Libië|リビア|利比亚|利比亞
MA|MAR|212|Morocco|Maroc|Marokko|Marruecos|Marrocos|Marocco|モロッコ|摩洛哥
MC|MCO|377|Monaco|Mónaco|Mônaco|モナコ|摩纳哥|摩納哥
MD|MDA|373|Moldova|Moldavie|Republik Moldau|Moldavia|Moldávia|Moldavië|モルドバ|摩尔多瓦|摩爾多瓦
ME|MNE|382|Montenegro|Monténégro|モンテネグロ|黑山|蒙特內哥羅
MF|MAF|590|St. Martin|Saint-Martin|San Martín|São Martinho|Saint Martin|サン・マルタン|法属圣马丁|法屬聖馬丁
MG|MDG|261|Madagascar|Madagaskar|マダガスカル|马达加斯加|馬達加斯加
MH|MHL|692|Marshall Islands|Îles Marshall|Marshallinseln|Islas Marshall|Ilhas Marshall|Isole Marshall|Marshalleilanden|マーシャル諸島|马绍尔群岛|馬紹爾群島
MK|MKD|389|North Macedonia|Macédoine du Nord|Nordmazedonien|Macedonia del Norte|Macedônia do Norte|Macedonia del Nord|Noord-Macedonië|北マケドニア|北马其顿|北馬其頓
ML|MLI|223|Mali|マリ|马里|馬利
MM|MMR|95|Myanmar (Burma)|Myanmar (Birmanie)|Myanmar|Myanmar (Birmania)|Mianmar (Birmânia)|Myanmar (Birma)|ミャンマー (ビルマ)|缅甸|緬甸
MN|MNG|976|Mongolia|Mongolie|Mongolei|Mongólia|Mongolië|モンゴル|蒙古
MO|MAC|853|Macao|Macau|マカオ|澳门|澳門
MP|MNP|1|Northern Mariana Islands|Îles Mariannes du Nord|Nördliche Marianen|Islas Marianas del Norte|Ilhas Marianas do Norte|Isole Marianne Settentrionali|Noordelijke Marianen|北マリアナ諸島|北马里亚纳群岛|北馬利安納群島
MQ|MTQ|596|Martinique|Martinica|マルティニーク|马提尼克|馬丁尼克
MR|MRT|222|Mauritania|Mauritanie|Mauretanien|Mauritânia|Mauritanië|モーリタニア|毛里塔尼亚|茅利塔尼亞
MS|MSR|1|Montserrat|モントセラト|蒙特塞拉特|蒙哲臘
MT|MLT|356|Malta|Malte|マルタ|马耳他|馬爾他
MU|MUS|230|Mauritius|Maurice|Mauricio|Maurício|モーリシャス|毛里求斯|模里西斯
MV|MDV|960|Maldives|Malediven|Maldivas|Maldive|Maldiven|モルディブ|马尔代夫|馬爾地夫
MW|MWI|265|Malawi|Malaui|マラウイ|马拉维|馬拉威
MX|MEX|52|Mexico|Mexique|Mexiko|México|Messico|メキシコ|墨西哥
MY|MYS|60|Malaysia|Malaisie|Malasia|Malásia|Maleisië|マレーシア|马来西亚|馬來西亞
MZ|MOZ|258|Mozambique|Mosambik|Moçambique|Mozambico|モザンビーク|莫桑比克|莫三比克
NA|NAM|264|Namibia|Namibie|Namíbia|Namibië|ナミビア|纳米比亚|納米比亞
NC|NCL|687|New Caledonia|Nouvelle-Calédonie|Neukaledonien|Nueva Caledonia|Nova Caledônia|Nuova Caledonia|Nieuw-Caledonië|ニューカレドニア|新喀里多尼亚|新喀里多尼亞
NE|NER|227|Niger|Níger|ニジェール|尼日尔|尼日
NF|NFK|672|Norfolk Island|Île Norfolk|Norfolkinsel|Isla Norfolk|Ilha Norfolk|Isola Norfolk|Norfolk|ノーフォーク島|诺福克岛|諾福克島
NG|NGA|234|Nigeria|Nigéria|ナイジェリア|尼日利亚|奈及利亞
NI|NIC|505|Nicaragua|Nicarágua|ニカラグア|尼加拉瓜
NL|NLD|31|Netherlands|Pays-Bas|Niederlande|Países Bajos|Países Baixos|Paesi Bassi|Nederland|オランダ|荷兰|荷蘭
NO|NOR|47|Norway|Norvège|Norwegen|Noruega|Norvegia|Noorwegen|ノルウェー|挪威
NP|NPL|977|Nepal|Népal|ネパール|尼泊尔|尼泊爾
NR|NRU|674|Nauru|ナウル|瑙鲁|諾魯
NU|NIU|683|Niue|ニウエ|纽埃|紐埃島
NZ|NZL|64|New Zealand|Nouvelle-Zélande|Neuseeland|Nueva Zelanda|Nova Zelândia|Nuova Zelanda|Nieuw-Zeeland|ニュージーランド|新西兰|紐西蘭
OM|OMN|968|Oman|Omán|Omã|オマーン|阿曼
PA|PAN|507|Panama|Panamá|パナマ|巴拿马|巴拿馬
PE|PER|51|Peru|Pérou|Perú|Perù|ペルー|秘鲁|秘魯
PF|PYF|689|French Polynesia|Polynésie française|Französisch-Polynesien|Polinesia Francesa|Polinésia Francesa|Polinesia Francese|Frans-Polynesië|仏領ポリネシア|法属波利尼西亚|法屬玻里尼西亞
PG|PNG|675|Papua New Guinea|Papouasie-Nouvelle-Guinée|Papua-Neuguinea|Papúa Nueva Guinea|Papua-Nova Guiné|Papua Nuova Guinea|Papoea-Nieuw-Guinea|パプアニューギニア|巴布亚新几内亚|巴布亞紐幾內亞
PH|PHL|63|Philippines|Philippinen|Filipinas|Filippine|Filipijnen|フィリピン|菲律宾|菲律賓
PK|PAK|92|Pakistan|Pakistán|Paquistão|パキスタン|巴基斯坦
PL|POL|48|Poland|Pologne|Polen|Polonia|Polônia|ポーランド|波兰|波蘭
PM|SPM|508|St. Pierre & Miquelon|Saint-Pierre-et-Miquelon|St. Pierre und Miquelon|San Pedro y Miquelón|São Pedro e Miquelão|Saint-Pierre e Miquelon|Saint-Pierre en Miquelon|サンピエール島・ミクロン島|圣皮埃尔和密克隆群岛|聖皮埃與密克隆群島
PN|PCN||Pitcairn Islands|Îles Pitcairn|Pitcairninseln|Islas Pitcairn|Ilhas Pitcairn|Isole Pitcairn|Pitcairneilanden|ピトケアン諸島|皮特凯恩群岛|皮特肯群島
PR|PRI|1|Puerto Rico|Porto Rico|Portorico|プエルトリコ|波多黎各
PS|PSE|970|Palestine|Palästina|Palestina|パレスチナ|巴勒斯坦
PT|PRT|351|Portugal|Portogallo|ポルトガル|葡萄牙
PW|PLW|680|Palau|Palaos|パラオ|帕劳|帛琉
PY|PRY|595|Paraguay|Paraguai|パラグアイ|巴拉圭
QA|QAT|974|Qatar|Katar|Catar|カタール|卡塔尔|卡達
RE|REU|262|Réunion|La Réunion|Reunión|Reunião|Riunione|レユニオン|留尼汪|留尼旺
RO|ROU|40|Romania|Roumanie|Rumänien|Rumanía|Romênia|Roemenië|ルーマニア|罗马尼亚|羅馬尼亞
RS|SRB|381|Serbia|Serbie|Serbien|Sérvia|Servië|セルビア|塞尔维亚|塞爾維亞
RU|RUS|7|Russia|Russie|Russland|Rusia|Rússia|Rusland|ロシア|俄罗斯|俄羅斯
RW|RWA|250|Rwanda|Ruanda|ルワンダ|卢旺达|盧安達
SA|SAU|966|Saudi Arabia|Arabie saoudite|Saudi-Arabien|Arabia Saudí|Arábia Saudita|Arabia Saudita|Saoedi-Arabië|サウジアラビア|沙特阿拉伯|沙烏地阿拉伯
SB|SLB|677|Solomon Islands|Îles Salomon|Salomonen|Islas Salomón|Ilhas Salomão|Isole Salomone|Salomonseilanden|ソロモン諸島|所罗门群岛|索羅門群島
SC|SYC|248|Seychelles|Seychellen|Seicheles|セーシェル|塞舌尔|塞席爾
SD|SDN|249|Sudan|Soudan|Sudán|Sudão|Soedan|スーダン|苏丹|蘇丹
SE|SWE|46|Sweden|Suède|Schweden|Suecia|Suécia|Svezia|Zweden|スウェーデン|瑞典
SG|SGP|65|Singapore|Singapour|Singapur|Singapura|シンガポール|新加坡
SH|SHN|290|St. Helena|Sainte-Hélène|Santa Elena|Santa Helena|Sant’Elena|Sint-Helena|セントヘレナ|圣赫勒拿|聖赫勒拿島
SI|SVN|386|Slovenia|Slovénie|Slowenien|Eslovenia|Eslovênia|Slovenië|スロベニア|斯洛文尼亚|斯洛維尼亞
SJ|SJM|47|Svalbard & Jan Mayen|Svalbard et Jan Mayen|Spitzbergen und Jan Mayen|Svalbard y Jan Mayen|Svalbard e Jan Mayen|Spitsbergen en Jan Mayen|スバールバル諸島・ヤンマイエン島|斯瓦尔巴和扬马延|挪威屬斯瓦巴及尖棉
SK|SVK|421|Slovakia|Slovaquie|Slowakei|Eslovaquia|Eslováquia|Slovacchia|Slowakije|スロバキア|斯洛伐克
SL|SLE|232|Sierra Leone|Sierra Leona|Serra Leoa|シエラレオネ|塞拉利昂|獅子山
SM|SMR|378|San Marino|Saint-Marin|サンマリノ|圣马力诺|聖馬利諾
SN|SEN|221|Senegal|Sénégal|セネガル|塞内加尔|塞內加爾
SO|SOM|252|Somalia|Somalie|Somália|Somalië|ソマリア|索马里|索馬利亞
SR|SUR|597|Suriname|Surinam|スリナム|苏里南|蘇利南
SS|SSD|211|South Sudan|Soudan du Sud|Südsudan|Sudán del Sur|Sudão do Sul|Sud Sudan|Zuid-Soedan|南スーダン|南苏丹|南蘇丹
ST|STP|239|São Tomé & Príncipe|Sao Tomé-et-Principe|São Tomé und Príncipe|Santo Tomé y Príncipe|São Tomé e Príncipe|Sao Tomé en Principe|サントメ・プリンシペ|圣多美和普林西比|聖多美普林西比
SV|SLV|503|El Salvador|Salvador|エルサルバドル|萨尔瓦多|薩爾瓦多
SX|SXM|1|Sint Maarten|Saint-Martin (partie néerlandaise)|Sint-Maarten|シント・マールテン|荷属圣马丁|荷屬聖馬丁
SY|SYR|963|Syria|Syrie|Syrien|Siria|Síria|Syrië|シリア|叙利亚|敘利亞
SZ|SWZ|268|Eswatini|Esuatini|Essuatíni|エスワティニ|斯威士兰|史瓦帝尼
TC|TCA|1|Turks & Caicos Islands|Îles Turques-et-Caïques|Turks- und Caicosinseln|Islas Turcas y Caicos|Ilhas Turcas e Caicos|Isole Turks e Caicos|Turks- en Caicoseilanden|タークス・カイコス諸島|特克斯和凯科斯群岛|土克斯及開科斯群島
TD|TCD|235|Chad|Tchad|Tschad|Chade|Ciad|Tsjaad|チャド|乍得|查德
TF|ATF||French Southern Territories|Terres australes françaises|Französische Süd- und Antarktisgebiete|Territorios Australes Franceses|Territórios Franceses do Sul|Terre Australi Francesi|Franse Gebieden in de zuidelijke Indische Oceaan|仏領極南諸島|法属南部领地|法屬南部屬地
TG|TGO|228|Togo|トーゴ|多哥
TH|THA|66|Thailand|Thaïlande|Tailandia|Tailândia|Thailandia|タイ|泰国|泰國
TJ|TJK|992|Tajikistan|Tadjikistan|Tadschikistan|Tayikistán|Tadjiquistão|Tagikistan|Tadzjikistan|タジキスタン|塔吉克斯坦|塔吉克
TK|TKL|690|Tokelau|トケラウ|托克劳|托克勞群島
TL|TLS|670|Timor-Leste|Timor oriental|Timor Est|Oost-Timor|東ティモール|东帝汶|東帝汶
TM|TKM|993|Turkmenistan|Turkménistan|Turkmenistán|Turcomenistão|トルクメニスタン|土库曼斯坦|土庫曼
TN|TUN|216|Tunisia|Tunisie|Tunesien|Túnez|Tunísia|Tunesië|チュニジア|突尼斯|突尼西亞
TO|TON|676|Tonga|トンガ|汤加|東加
TR|TUR|90|Türkiye|Turquie|Türkei|Turquía|Turquia|Turchia|Turkije|トルコ|土耳其
TT|TTO|1|Trinidad & Tobago|Trinité-et-Tobago|Trinidad und Tobago|Trinidad y Tobago|Trinidad e Tobago|Trinidad en Tobago|トリニダード・トバゴ|特立尼达和多巴哥|千里達及托巴哥
TV|TUV|688|Tuvalu|ツバル|图瓦卢|吐瓦魯
TW|TWN|886|Taiwan|Taïwan|Taiwán|台湾|台灣
TZ|TZA|255|Tanzania|Tanzanie|Tansania|Tanzânia|タンザニア|坦桑尼亚|坦尚尼亞
UA|UKR|380|Ukraine|Ucrania|Ucrânia|Ucraina|Oekraïne|ウクライナ|乌克兰|烏克蘭
UG|UGA|256|Uganda|Ouganda|Oeganda|ウガンダ|乌干达|烏干達
UM|UMI||U.S. Outlying Islands|Îles mineures éloignées des États-Unis|Amerikanische Überseeinseln|Islas menores alejadas de EE. UU.|Ilhas Menores Distantes dos EUA|Isole Minori Esterne degli Stati Uniti|Kleine afgelegen eilanden van de Verenigde Staten|合衆国領有小離島|美国本土外小岛屿|美國本土外小島嶼
US|USA|1|United States|États-Unis|Vereinigte Staaten|Estados Unidos|Stati Uniti|Verenigde Staten|アメリカ合衆国|美国|美國
UY|URY|598|Uruguay|Uruguai|ウルグアイ|乌拉圭|烏拉圭
UZ|UZB|998|Uzbekistan|Ouzbékistan|Usbekistan|Uzbekistán|Uzbequistão|Oezbekistan|ウズベキスタン|乌兹别克斯坦|烏茲別克
VA|VAT|39|Vatican City|État de la Cité du Vatican|Vatikanstadt|Ciudad del Vaticano|Cidade do Vaticano|Città del Vaticano|Vaticaanstad|バチカン市国|梵蒂冈|梵蒂岡
VC|VCT|1|St. Vincent & Grenadines|Saint-Vincent-et-les Grenadines|St. Vincent und die Grenadinen|San Vicente y las Granadinas|São Vicente e Granadinas|Saint Vincent e Grenadine|Saint Vincent en de Grenadines|セントビンセント及びグレナディーン諸島|圣文森特和格林纳丁斯|聖文森及格瑞那丁
VE|VEN|58|Venezuela|ベネズエラ|委内瑞拉|委內瑞拉
VG|VGB|1|British Virgin Islands|Îles Vierges britanniques|Britische Jungferninseln|Islas Vírgenes Británicas|Ilhas Virgens Britânicas|Isole Vergini Britanniche|Britse Maagdeneilanden|英領ヴァージン諸島|英属维尔京群岛|英屬維京群島
VI|VIR|1|U.S. Virgin Islands|Îles Vierges des États-Unis|Amerikanische Jungferninseln|Islas Vírgenes de EE. UU.|Ilhas Virgens Americanas|Isole Vergini Americane|Amerikaanse Maagdeneilanden|米領ヴァージン諸島|美属维尔京群岛|美屬維京群島
VN|VNM|84|Vietnam|Viêt Nam|Vietnã|ベトナム|越南
VU|VUT|678|Vanuatu|バヌアツ|瓦努阿图|萬那杜
WF|WLF|681|Wallis & Futuna|Wallis-et-Futuna|Wallis und Futuna|Wallis y Futuna|Wallis e Futuna|Wallis en Futuna|ウォリス・フツナ|瓦利斯和富图纳|瓦利斯群島和富圖那群島
WS|WSM|685|Samoa|サモア|萨摩亚|薩摩亞
YE|YEM|967|Yemen|Yémen|Jemen|Iêmen|イエメン|也门|葉門
YT|MYT|262|Mayotte|マヨット|马约特|馬約特島
ZA|ZAF|27|South Africa|Afrique du Sud|Südafrika|Sudáfrica|África do Sul|Sudafrica|Zuid-Afrika|南アフリカ|南非
ZM|ZMB|260|Zambia|Zambie|Sambia|Zâmbia|ザンビア|赞比亚|尚比亞
ZW|ZWE|263|Zimbabwe|Simbabwe|Zimbabue|Zimbábue|ジンバブエ|津巴布韦|辛巴威
AC||247|Ascension Island|Île de l’Ascension|Ascension|Isla de la Ascensión|Ilha de Ascensão|Isola Ascensione|アセンション島|阿森松岛|阿森松島
TA||290|Tristan da Cunha|Tristán de Acuña|Tristão da Cunha|トリスタン・ダ・クーニャ|特里斯坦-达库尼亚群岛|特里斯坦達庫尼亞群島
XK||383|Kosovo|コソボ|科索沃
"""


def _fold(value):
    # Keep non-Latin letters (including Japanese dakuten); strip Latin accents.
    result = []
    latin = False
    for c in unicodedata.normalize("NFKD", str(value or "")).casefold():
        if unicodedata.combining(c):
            if not latin:
                result.append(c)
        else:
            latin = "LATIN" in unicodedata.name(c, "")
            result.append(c)
    return re.sub(r"[\W_]+", " ", unicodedata.normalize("NFC", "".join(result))).strip()


_NAMES = {}
_ISO = {}
_DIAL = {}
_ALIASES = {}
for row in _DATA.strip().splitlines():
    iso, iso3, code, *names = row.split("|")
    _NAMES[iso] = names
    _ISO[iso] = iso
    if iso3:
        _ISO[iso3] = iso
    if code:
        _DIAL[iso] = code
    for name in names:
        _ALIASES.setdefault(_fold(name), set()).add(iso)

# Common long, short and historic spellings still used by ATSs.
for iso, names in {
    "US": ["United States of America", "États-Unis d'Amérique", "USA", "U.S.A."],
    "GB": ["UK", "U.K.", "Great Britain", "United Kingdom of Great Britain and Northern Ireland"],
    "KR": ["Republic of Korea", "Korea, Republic of"],
    "KP": ["Democratic People's Republic of Korea"],
    "CZ": ["Czech Republic"],
    "CI": ["Ivory Coast"],
    "TR": ["Turkey"],
    "RU": ["Russian Federation"],
    "VN": ["Viet Nam"],
    "TW": ["Taiwan"],
    "BO": ["Bolivia"],
    "IR": ["Iran"],
    "TZ": ["Tanzania"],
    "MD": ["Moldova"],
    "LA": ["Laos"],
    "SY": ["Syria"],
    "VE": ["Venezuela"],
}.items():
    for name in names:
        _ALIASES.setdefault(_fold(name), set()).add(iso)

_CODES = set(_DIAL.values())
_CODE_ONLY = re.compile(r"(\+?)\s*([1-9]\d{0,3})$")
_CODE_SUFFIX = re.compile(r"\s*\(?\+\s*([1-9]\d{0,3})\s*\)?\s*$")
_CODE_PREFIX = re.compile(r"\(?\+\s*([1-9]\d{0,3})\s*\)?\s*[-:,\u2013\u2014]?\s*(?=[^\W\d_(])")
_BARE_SUFFIX = re.compile(r"\s*(?:[-:,\u2013\u2014]\s*([1-9]\d{0,3})|\(\s*([1-9]\d{0,3})\s*\))$")
_TWO_NAMES = re.compile(r"(.+?)\s*(?:\(([^()]+)\)|\s[-/|\u2013\u2014]\s(.+))")


def _two_names(value):
    """"India (IND)", "IN - India", "India (\u092d\u093e\u0930\u0924)": one country said twice. None when the second part could be anything else."""
    m = _TWO_NAMES.fullmatch(value)
    if not m:
        return None
    one, second = _country(m[1].strip()), (m[2] or m[3]).strip()
    other = _country(second)
    if one and other:
        return one if one == other else None
    letters = [c for c in second if c.isalpha()]
    foreign = bool(letters) and not any("LATIN" in unicodedata.name(c, "") for c in letters) and not re.search(r"\d", second)
    return one if one and foreign else None


def _country(value, option=False):
    value = str(value or "").strip()
    ids = _ALIASES.get(_fold(value), set())
    if len(ids) == 1:
        return next(iter(ids))
    # Mixed-case words such as "No" in a Yes/No list are not ISO options.
    if not ids and value.isupper():
        return _ISO.get(value.upper())
    return None


def _parts(value, option=False):
    value = unicodedata.normalize("NFKC", str(value or "")).strip()
    code = _CODE_ONLY.fullmatch(value)
    if code:
        return None, code.group(2), bool(code.group(1))
    code = _CODE_SUFFIX.search(value)
    if code:
        return _country(value[:code.start()], option), code.group(1), True
    if option and (code := _CODE_PREFIX.match(value)):  # "+91 India"
        name = value[code.end():].strip(" )")
        return _country(name) or _two_names(name), code.group(1), True
    if option and (code := _BARE_SUFFIX.search(value)):  # "India - 91": a number without "+" is the code only when it is the one of that country
        iso, digits = _country(value[:code.start()]), code.group(1) or code.group(2)
        if iso and _DIAL.get(iso) == digits:
            return iso, digits, True
    # An actual international phone number (with or without separators).
    if not option and re.fullmatch(r"\+[\d ()-]{7,25}", value):
        number = re.sub(r"\D", "", value)
        prefix = next((number[:n] for n in (1, 2, 3) if number[:n] in _CODES), None)
        return None, prefix, True
    return _country(value, option) or (_two_names(value) if option else None), None, False


def calling_code(phone, country="") -> str | None:
    """Return the international calling code as digits, using the phone prefix first."""
    _, code, international = _parts(phone)
    if international and code:
        return code
    return _DIAL.get(_country(country))


def _compatible(iso, code):
    known = _DIAL.get(iso)
    return not known or not code or known == code or (known == "1" and code.startswith("1") and len(code) == 4)


def match_locale_option(options, answer, repair=str):
    """Return (handled, index). An ambiguous locale choice must not fall back to fuzzy matching."""
    country, code, explicit = _parts(repair(answer))
    if not country and not code:
        return False, None
    parsed = []
    for i, option in enumerate(options):
        if option.get("placeholder"):
            continue
        name, dial, marked = _parts(repair(str(option.get("text") or "")), option=True)
        parsed.append((i, name, dial, marked))
    dial_list = any(marked for _, _, _, marked in parsed) or (
        bool(parsed) and all(dial in _CODES for _, _, dial, _ in parsed)
        and any(len(dial) > 1 for _, _, dial, _ in parsed))
    country_list = any(name for _, name, _, _ in parsed)
    if not (country and (country_list or dial_list) or code and (dial_list or explicit and any(
            dial for _, _, dial, _ in parsed))):
        return False, None
    if country and not _compatible(country, code):
        return True, None
    hits = []
    for i, name, dial, _ in parsed:
        if name and not _compatible(name, dial):
            continue
        if country:
            if name and name != country:
                continue
            if not name and (not dial or dial != (code or _DIAL.get(country))):
                continue
            if code and dial and dial != code:
                continue
        elif not dial or dial != code:
            continue
        hits.append(i)
    return True, hits[0] if len(hits) == 1 else None


def match_country_of_code(options, phone, country):
    """The phone code on a list that names a country in every entry: his own, when the number is one of it. America and Canada share a code."""
    iso = _country(country)
    if not iso or not calling_code(phone) or calling_code(phone) != _DIAL.get(iso):
        return None
    parsed = [(i, _parts(str(o.get("text") or ""), option=True)) for i, o in enumerate(options) if not o.get("placeholder")]
    if len(parsed) < 2 or not all(name and _compatible(name, dial) for _, (name, dial, _) in parsed):
        return None
    hits = [i for i, (name, _, _) in parsed if name == iso]
    return hits[0] if len(hits) == 1 else None


def says_country(answer, phone, country) -> bool:
    """Is a saved reply ("+91", "India") the country, or the code, that the profile states too?"""
    iso, code, _ = _parts(answer)
    return bool(iso or code) and iso in (None, _country(country)) and code in (None, calling_code(phone, country))


def search_terms(answer, phone=False):
    """Search a lazy dropdown by known country names or its calling code, never the full phone number."""
    country, code, _ = _parts(answer)
    if phone and not code and country:
        code = _DIAL.get(country)
    if phone and not country and code:
        regions = [iso for iso, dial in _DIAL.items() if dial == code]
        if len(regions) == 1:
            country = regions[0]
    terms = ([] if phone else [str(answer)]) + (_NAMES.get(country, []) if country else [])
    if phone and code:
        terms = ["+" + code, code] + terms
    return list(dict.fromkeys(terms))


# The one table of cities and home states. form_qa and career_apply_decide had their own copies.
HOME_STATES = ("andhra pradesh|arunachal pradesh|assam|bihar|chhattisgarh|goa|gujarat|haryana|himachal pradesh|jharkhand|karnataka|kerala|madhya pradesh|"
                "maharashtra|manipur|meghalaya|mizoram|nagaland|odisha|rajasthan|sikkim|tamil nadu|telangana|tripura|uttar pradesh|uttarakhand|west bengal").split("|")
# Cities large enough to stand alone in a job location. A city that is not here is read only next to its country.
CITY_COUNTRY = {city: iso for iso, cities in {
    "IN": "bangalore|mumbai|navi mumbai|thane|pune|hyderabad|chennai|delhi|noida|gurgaon|kolkata|ahmedabad|kochi|jaipur|indore|coimbatore|chandigarh|nagpur|nashik|lucknow|bhopal|"
          "surat|vadodara|mysore|mangalore|thiruvananthapuram|visakhapatnam|vijayawada|bhubaneswar|patna|ranchi|dehradun|faridabad|ghaziabad|mohali|goa",
    "GB": "london|manchester|edinburgh|birmingham|bristol", "FR": "paris|lyon|toulouse|nantes", "DE": "berlin|munich|frankfurt|hamburg|stuttgart|cologne", "NL": "amsterdam|rotterdam|eindhoven|utrecht",
    "IE": "dublin", "CH": "zurich|geneva|basel", "ES": "madrid|barcelona", "IT": "milan|rome|turin", "SE": "stockholm|gothenburg", "DK": "copenhagen", "NO": "oslo", "FI": "helsinki", "BE": "brussels",
    "AT": "vienna", "PL": "warsaw|krakow", "CZ": "prague", "PT": "lisbon", "JP": "tokyo|osaka", "SG": "singapore", "AE": "dubai|abu dhabi", "AU": "sydney|melbourne|brisbane|perth",
    "CA": "toronto|vancouver|montreal|ottawa", "US": "new york|san francisco|seattle|austin|boston|chicago|los angeles|denver|atlanta|dallas|houston|san jose",
}.items() for city in cities.split("|")}
CITY_ALIAS = {"gurugram": "gurgaon", "calcutta": "kolkata", "madras": "chennai", "new delhi": "delhi", "trivandrum": "thiruvananthapuram", "cochin": "kochi", "poona": "pune",
               "mysuru": "mysore", "mangaluru": "mangalore", "vizag": "visakhapatnam", "baroda": "vadodara", "bengaluru": "bangalore", "bombay": "mumbai"}
