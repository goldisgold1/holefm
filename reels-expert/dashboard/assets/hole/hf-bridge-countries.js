/* ISO 3166-1 country/territory picker. Shortcut membership is the owner's exact
   2026-10-15 list; "Tier 3" and "Easter Egg" are owner-defined labels. */
(function(){
  const codes=`AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ
BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ
CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ
DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR
GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY
HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP
KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY
MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ
NA NC NE NF NG NI NL NO NP NR NU NZ OM
PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW
SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ
TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ
VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW`.split(/\s+/);
  const names=typeof Intl.DisplayNames==='function'?new Intl.DisplayNames(['en'],{type:'region'}):null;
  const labels={CD:'Congo (DRC)',CG:'Congo (Republic)',CI:"Côte d'Ivoire",CV:'Cape Verde',FM:'Micronesia',KP:'Korea (North)',KR:'Korea (South)',PS:'Palestine',ST:'São Tomé and Príncipe'};
  const aliases={CD:'Democratic Republic of the Congo Congo-Kinshasa',CG:'Republic of the Congo Congo-Brazzaville',CV:'Cabo Verde',CI:'Ivory Coast',CZ:'Czech Republic',GB:'Britain Great Britain UK',KP:'North Korea',KR:'South Korea',LA:'Lao',MM:'Burma',SZ:'Swaziland',TL:'East Timor',TR:'Turkey',US:'United States of America USA',VN:'Viet Nam'};
  const countries=codes.map(code=>Object.freeze({code,name:labels[code]||names?.of(code)||code,aliases:aliases[code]||''})).sort((a,b)=>a.name.localeCompare(b.name,'en'));
  const preset=(id,label,list,hint)=>Object.freeze({id,label,codes:Object.freeze(list.split(' ')),hint});
  const presets=[
    preset('tier3','Tier 3','AO BJ BW BF BI CV CM CF TD KM CG CD CI DJ EG GQ ER SZ ET GA GM GH GN GW KE LS LR LY MG MW ML MR MU MA MZ NA NE NG RW ST SN SC SL SO ZA SS SD TZ TG TN UG ZM ZW BD BT KH CN IN ID KP KG LA MY MV MN MM NP PK PH LK TJ TH TL TM UZ VN BH IR IQ JO KW LB OM PS QA SA SY AE YE AM AZ BY GE MD RU UA FJ KI MH FM NR PW PG WS SB TO TV VU DZ AF','Your Tier 3 list'),
    preset('latam','LATAM','MX GT BZ SV HN NI CR PA CO VE GY SR GF EC PE BR BO PY CL AR UY CU DO HT JM PR TT BS BB AG DM GD KN LC VC','Your LATAM list'),
    preset('easter-egg','Easter Egg','IL','Israel (IL)')
  ];
  window.HFBridgeCountries=Object.freeze({countries:Object.freeze(countries),presets:Object.freeze(presets)});
})();
