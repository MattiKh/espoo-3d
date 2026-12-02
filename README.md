# Espoo 3D

Selaimessa toimiva 3D-kartta Espoosta. Siinä yhdistyvät maasto, rakennukset,
kaavoitus, vedet, väestö ja liikenne, ja kaikki tieto tulee avoimista lähteistä.
Espoon bussit, raitiovaunut, junat ja metro, Espoon vesillä liikkuvat alukset sekä Espoon
yllä lentävät koneet liikkuvat kartalla aina reaaliajassa 3D-malleina, ja latauksessa olevat
sähköautot näkyvät latauspaikoillaan. Bussin, raitiovaunun, junan, metron tai lautan kyytiin voi
hypätä klikkaamalla, jolloin kartta seuraa kulkuneuvoa yläpuolelta menosuunta ylöspäin.
"Seuraa sijaintiani" -painike keskittää kartan omaan sijaintiin ja kääntää sen siihen suuntaan,
johon puhelin osoittaa (kompassi), tai liikkuessa menosuuntaan.

## Paneeli

- Paneelin yläreunassa on KUHAMA-logo (`public/brand/`) ja otsikko ESPOO 3D (Space Grotesk
  -fontti Google Fontsista, 3D logon värillä) sekä sen alla "Avoimen datan visualisointi".
  Logo on CSS-maski, jonka väri tulee teemasta: vaaleassa logon oma petroli, tummassa
  vaaleampi. Samasta merkistä on tehty selaimen välilehden ja kotivalikon kuvakkeet.
- Leveällä näytöllä paneelin oikeassa reunassa on kahva (nuoli), josta paneeli liukuu kokonaan
  pois näkyvistä. Silloin vasemmasta reunasta pilkistää vain kahva, jossa on KUHAMA-merkki ja
  nuoli takaisin. Kapealla näytöllä paneeli on alareunassa, ja valikkonappi pienentää sen
  otsikkoriviksi (merkki, nimi ja nappi).
- Liikenne näkyy aina; paneelin Liikenne nyt -kohdassa näkyy ajoneuvojen ja lentokoneiden
  määrä lajeittain kahdessa sarakkeessa (sähköautot omalla rivillään).
- Rakennukset-kohdassa ovat järjestyksessä 3D-rakennukset, niiden väritys selitteineen,
  3D-puut metsissä ja Autoliikenne (mallinnettu), joka näyttää lähikuvassa mallinnetut autot
  kaikilla ajoteillä (ks. Autoliikenne (mallinnettu)).
- Aineistoja on viisitoista: kaupunginosien nimet, asemakaavan käyttötarkoitukset, vireillä
  olevat kaavat, ajantasa-asemakaava, maankäyttökartta, purot ja joet, asukkaat 250 m ruuduissa
  (3D), autoliikenne, tie- ja raideliikenteen melu, kiinteistörajat, kantakartan maastotiedot,
  sadetutka, kelikamerat ja liikennelaskurit. Oletuksena päällä ovat kaupunginosien nimet sekä
  purot ja joet. Sadetutka, kelikamerat ja liikennelaskurit näkyvät vasta, kun ne laittaa päälle
  paneelista (sadetutka ja kelikamerat ladataan valmiiksi taustalla, liikennelaskurien
  reaaliaikainen syöte avataan vasta päälle laitettaessa).
  Vedet ovat maaston pinnassa (HSY:n maanpeite), joten erillistä vesialuetasoa ei ole.
  Määrittelyt ovat tiedostossa `public/layers.js` (`LAYERS`).
- Kaupunginosan nimi on alueen rakennusten keskellä, koska kaupunginosien rajat ulottuvat
  usein merelle (`kaupunginosat_nimet.geojson`, `build_data.py kaupunginosat`).
- Espoon ja Kauniaisen rajat näkyvät aina mustana katkoviivana valkoisella reunuksella, myös
  merellä kulkevat rajat. Kauniainen on oma kaupunkinsa Espoon sisällä, ja sen alue on hieman tummennettu
  (`kuntarajat.geojson`, `build_data.py kuntarajat`). Rajat ovat HSY:n seutukartasta, koska
  Tilastokeskuksen 1:1 000 000 -raja on karkea; Kauniaisesta ei ole 3D-rakennuksia, koska ne
  tulevat Espoon aineistoista.
- Rakennusten värityksenä on käyttötarkoitus (oletus), valmistumisvuosi, korkeus tai luonnolliset
  värit (ks. Rakennusten värit). 3D-rakennukset ja 3D-puut voi ottaa pois samasta kohdasta.
- Pohjana on pelillinen maasto (ks. Pelillinen maasto): maanpeite tekstuureina, tiet viivoineen,
  3D-sillat ja metsissä 3D-puut. Puut voi ottaa pois (Rakennukset → 3D-puut metsissä tai osoite
  `?puut=0`). Aiemmin pohjana oli Espoon ilmakuva (vuodet 1976–2024); se poistettiin, kun
  pelillinen maasto kattoi koko Espoon.
- Sadetutka (Ilmatieteen laitos) näyttää sateen voimakkuuden (mm/h) pyöreäreunaisina alueina
  läpikuultavana värikerroksena 60 m maanpinnan yläpuolella (`public/sadetutka.js`). Pinnan peittävyys
  on heikossa sateessa (0,1 mm/h) 20 % ja kasvaa voimakkaassa 35 %:iin. Tihku (0,01–0,1 mm/h) on
  vaaleansininen ja haaleampi (14–20 %), ja sen pisaroita on harvemmassa, joten pieni sadevihma näkyy
  mutta laaja tihkualue ei peitä karttaa.
  Tutkakuva on Ilmatieteen laitoksen usean tutkan yhdistelmä (`radar_finland_cappi_rate`, CAPPI
  600 m:n korkeudella), 1 km:n ruudukko TM35FIN-koordinaatistossa; se haetaan WMS:stä kerran koko
  kartan alueelta niin, että yksi kuvapiste on yksi tutkan ruutu. Aiemmin käytetty taso
  `suomi_rr_eureffin` (500 m) lakkasi päivittymästä 30.11.2026. Tutka näyttää sateen 0,01 mm/h:sta
  (osittain läpinäkyvät kuvapisteet ovat alle 0,01 mm/h), ja kartalla näkyy kaikki se. Tihkuruutu,
  jonka naapureista alle kahdessa sataa, jätetään pois, koska yksittäiset heikot kaiut ovat usein
  tutkan kohinaa. Aiemmin alle 0,07 mm/h:n tihku jätettiin kokonaan pois, jolloin esim. 1.12.2026
  illan sadevihma (0,01–0,04 mm/h puolessa Espoon ruuduista) ei näkynyt lainkaan. Kuvan värit muunnetaan takaisin sateen
  voimakkuudeksi Ilmatieteen laitoksen väriskaalalla (haetaan selitteen JSON-muodosta; väri liukuu
  skaalan arvojen välillä, joten lähin kohta skaalalla antaa voimakkuuden), ja voimakkuus väritetään
  omalla skaalalla sinisestä violetin ja purppuran kautta tummanpunaiseen (`RADAR_STOPS`), jotta sade
  erottuu vihreästä maastosta. Varjostin pehmentää ruudut (kuutiollinen B-spline) ja leikkaa reunan,
  joten yksittäinen ruutu on pyöreä läiskä ja voimakkuus liukuu ruudusta toiseen.
  Sade liikkuu tutkakuvien välillä: kahden peräkkäisen kuvan (5 min välein) vertailusta arvioidaan
  liike 8 km:n lohkoittain (16 km:n ikkuna, siirtymä ensin karkeasti 2 km:n ruuduin ±8 km ja sitten
  tarkemmin 1 km:n ruuduin osaruudun tarkkuudella). Lohkot, joissa ei sada tai joissa vertailulla ei
  ole selvää minimiä, sekä naapureistaan poikkeavat lohkot täytetään naapureista, ja kenttä
  tasoitetaan. Varjostin siirtää sadetta kuvan ajasta nykyhetkeen jatkuvasti (enintään 15 min;
  vanhempi kuva jää paikalleen, ja selite kertoo siitä), ja uusi kuva liukuu edellisen tilalle
  neljässä sekunnissa, joten sade ei napsahda uuteen kohtaan. Lukemat ja pisarat liikkuvat sateen
  mukana, ja selitteessä on koko alueen liike (esim. "Sade liikkuu noin 60 km/h koilliseen").
  Esimerkkikuvissa liike pienensi kuvan vaihtumisen hyppyä noin 60 %; loppu on sadealueiden
  muodon muutosta, jonka liukuma tasoittaa.
  Pinnalla on pieniä pisaroita, jotka tuikkivat. Ne ovat
  sateen värisiä ja 90 % peittäviä, joten ne erottuvat läpikuultavasta pinnasta, ja voimakkaassa
  sateessa niitä on tiheämmässä. Pisaran koko on näytöllä lähes vakio (solun koko kahden potenssein;
  koosta toiseen liu'utaan vain lyhyellä zoomausvälillä, jottei pisaroita ole puoliksi kahdessa
  koossa), ja kauempana olevat häivytetään, jottei kuvio välky. Koko lasketaan sadepinnan
  mittakaavasta: lähikuvassa sadepinta on kameraa selvästi lähempänä kuin maanpinta, joten pisarat
  näkyisivät muuten suurennettuina (esim. 120 m korkeudelta kaksinkertaisina). Pisaroiden takia kartta piirretään jatkuvasti, kun sadetta on ja
  zoomaus on vähintään 9 (yleensä niin tehdään joka tapauksessa ajoneuvojen takia).
  Sadealueen päällä on voimakkuuden lukemia (esim. "2 mm/h") sateen värisinä läpikuultavina teksteinä
  tummalla reunuksella. Lukemat ovat noin 280 kuvapisteen välein tutkan ruudukossa (väli vaihtuu
  kahden potenssein zoomauksen mukaan), sadepinnan korkeudella näyttöön päin käännettyinä, ja ne
  pienenevät ja häivytetään kauempana. Lukema näytetään vain, jos kohdassa ja ainakin kuudessa
  ympäröivässä ruudussa sataa; arvo on niiden geometrinen keskiarvo pyöristettynä tasalukuun
  (0,1 … 100 mm/h).
  Pinta on 500 metrin verkko lähiympäristön korkeimman maanpinnan (Mapterhornin harva
  korkeusmalli, korostettuna kuten kartalla) yläpuolella, joten mäet eivät puhkaise sitä; yli
  90-metriset rakennukset nousevat sen läpi. Uusin kuva-aika luetaan kahden minuutin välein, ja aika on
  kuvan osoitteessa, jottei selain näytä vanhaa kuvaa.

## Käynnistys

```bash
python3 server.py
```

Avaa sitten http://localhost:8765. Kartta tarvitsee verkkoyhteyden, koska
karttakuvat ja korkeusmalli (siltojen kohtia lukuun ottamatta) haetaan suoraan
lähdepalveluista.

## Aineistojen päivitys

```bash
python3 scripts/build_data.py
```

Skripti lataa aineistot Espoon, HSY:n ja Tilastokeskuksen rajapinnoista kansioon `cache/`,
muuntaa ne GeoJSONiksi (`data/`) ja tekee niistä vektoritiilet
(`public/tiles/`). Siltojen tiedot tallentuvat tiedostoon `public/data/sillat.json` ja
raiteet tiedostoon `public/data/raiteet.json`, bussien ajotiet tiedostoon `public/data/ajotiet.json`,
liikennemalli tiedostoon `public/data/liikennemalli.json` (`python3 scripts/build_data.py
liikennemalli`; ensimmäinen ajo hakee LAM-pisteiden kolmen viikon raakadatan, noin 670 asemapäivää ja
2–3 Gt, noin 15 min; välimuistiin jää vain koottu data)
ja sähköautojen latauspaikat pysäköintiruutuineen
tiedostoon `public/data/lataus.json`. Rakennusten kaltevat katot tallentuvat kansioon
`public/tiles/katot` (`python3 scripts/build_data.py katot`; ensimmäinen ajo lataa koko
Espoon 3D-mallin, noin 2,5 Gt), ja rakennusten luonnolliset värit lasketaan saman mallin
valokuvista (`python3 scripts/build_data.py rakennusvarit`; ensimmäinen ajo hakee noin
172 000 pintakuvaa, noin kaksi tuntia). Tiilitykseen tarvitaan
[tippecanoe](https://github.com/felt/tippecanoe) (`brew install tippecanoe`) ja siltojen
korkeusmallin tiiliin Pythonin numpy ja Pillow (`pip3 install numpy pillow`). Pelillisen
maaston aineistot tehdään komennolla `python3 scripts/build_data.py sillat maanpeite` (sillat ensin,
sillä viivat tarkistetaan pelillisen korkeusmallin pinnasta). Ensimmäinen ajo hakee HSY:ltä noin
4 000 maanpeiteruutua (noin 30 min), Espoon WFS:stä kantakartan viivat ja OpenStreetMapista väylät
(Overpass, ruuhkassa jopa tunti); välimuistista koko ajo vie noin 40 min. Pelkät viivat ja sillat
(maanpeite valmiina) tekee `python3 scripts/build_data.py pelimaasto` (noin 2 min välimuistista).
Jos haluat ladata aineistot uudelleen, poista ensin `cache/`. Yksittäisen
aineiston voi päivittää nimellä, esim. `python3 scripts/build_data.py
maankaytto tiilet`. Kansiot `cache/` ja `data/` eivät ole versionhallinnassa;
valmiit tiilet ovat.

## Julkaisu (Netlify)

Netlify julkaisee `public/`-kansion sellaisenaan aina, kun GitHubin `main`-haaraan
tulee muutos. Asetukset ovat tiedostossa `netlify.toml`: build-komentoa ei ole.
Lentokoneiden sijainnit (adsb.fi) välitetään reitin `/proxy/adsb/...` kautta, koska palvelu ei
salli selaimen suoria hakuja; `server.py` tekee saman paikallisesti. Jos kartta julkaistaan
palvelussa, jossa välitystä ei ole (esim. GitHub Pages), lentokoneita ei näy, mutta muu kartta
toimii.

Vektoritiilet ovat gzip-pakattuja, ja selain purkaa ne itse (`app.js`), joten
palvelimen ei tarvitse lähettää `Content-Encoding`-otsaketta.

## Lähteet

| Aineisto | Lähde |
|---|---|
| Rakennukset (pohja ja mitattu korkeus, LOD0) | Espoo WFS `bldg:building_lod0` |
| Kaltevat katot ja epäilyttävien korkeuksien korjaus (kattopinnat, LOD2) | Espoo WFS `bldg:building_lod2` |
| Puuttuvat rakennukset (pohja, kerrosluku) | Espoo WFS `GIS:Rakennukset` |
| Rakennuksen lisätiedot (kerrosala, tilavuus, lämmitys ym.) klikattaessa | Espoo WFS `GIS:Rakennukset` |
| Asemakaavan käyttötarkoitukset, vireillä olevat kaavat, autoliikennemäärät | Espoo WFS `GIS:*` |
| Ajantasa-asemakaava, maankäyttökartta, melu, kiinteistörajat, kantakartta | Espoo WMS |
| Sadetutka, sateen voimakkuus (mm/h) | Ilmatieteen laitos, avoin WMS `radar_finland_cappi_rate` (CC BY 4.0) |
| Purot ja joet, virtaussuunnat ja rummut | © OpenStreetMap-tekijät (ODbL), Overpass API |
| Purojen sijainnin tarkistus (vesialueiden keskilinja) | HSY:n maanpeite 2024, WFS |
| Valuma-alueet ja niiden purkupisteet (yläpuolinen valuma-ala) | Syke, valuma-aluejako (INSPIRE WFS, CC BY 4.0) |
| Espoonjoen virtaama (päiväarvot 1995 alkaen) | Syke, hydrologiarajapinta (CC BY 4.0) |
| Väestöruudukko 250 m (2025) | HSY WFS |
| Maanpeiteluokat (pelillinen maasto) | HSY:n maanpeiteaineisto 2024, WMS |
| Teiden reunaviivat ja kadunnimet (pelillinen maasto) | Espoo WFS `kanta:Liikennevayla`, `kanta:Kevyenliikenteenvayla`, `kanta:Polku`, `kanta:Paikannimi` |
| Korkeusmalli 2 m | Maanmittauslaitos (CC BY 4.0), tiilet: Mapterhorn |
| Bussien, raitiovaunujen, lähijunien ja metron sijainnit (bussien nopeus myös liikennemallin mittarina) | HSL:n HFP-rajapinta (MQTT, CC BY 4.0) |
| Kauko- ja tavarajunien sijainnit ja tiedot | Fintraffic / Digitraffic (MQTT ja REST, CC BY 4.0) |
| Espoon ja Kauniaisen raja (ajoneuvojen rajaus) | Tilastokeskus, kunnat 1:1 000 000 |
| Kauniaisen raja kartalla | HSY:n seutukartta, kunnat 2021 (WFS) |
| Siltojen reunaviivat ja kansien korkeudet | Espoo WFS `kanta:Silta` (kantakartta) |
| Ajoväylien reunaviivat siltojen kohdalla (kansien täydennys, korkeusmallia uudemmat tiet) | Espoo WFS `kanta:Liikennevayla`, `kanta:Kevyenliikenteenvayla`; tiet © OpenStreetMap |
| Raiteiden keskilinjat korkeuksineen (kuoppien täyttö) | Espoo WFS `kanta:Raide` (kantakartta) |
| Alusten sijainnit, nimet, tyypit, mitat ja määränpäät | Fintraffic / Digitraffic AIS (REST, CC BY 4.0) |
| Lentokoneiden sijainnit, korkeudet, konetyypit | adsb.fi:n avoin ADS-B-rajapinta (välityspalvelimen kautta) |
| Lentojen reitit ja lentoyhtiöt | adsbdb.com (lentotunnuksen mukaan) |
| Haukilahden vesitornin muoto | Wikipedia (Haukilahti water tower), Docomomo Suomi |
| Otaniemen vesitornin muoto | Otaniemen vesitornin rakennushistoriaselvitys (ark-byroo 2017), Espoon LOD2-malli |
| Junien, metron ja raitiovaunujen raiteet ja pysähtymispaikat | © OpenStreetMap-tekijät (ODbL), Overpass API |
| Ajotiet, kaistamäärät ja yksisuuntaisuus (bussit ajoradan oikealle puolelle) | © OpenStreetMap-tekijät (ODbL), Overpass API |
| Sähköautojen latauspaikat ja latauspisteiden tila | Fintraffic / Digitraffic AFIR (REST, CC BY 4.0) |
| Tieliikenteen kelikamerat (sijainnit ja kuvat) | Fintraffic / Digitraffic weathercam (REST, CC BY 4.0) |
| Autojen määrät ja nopeudet LAM-pisteissä | Fintraffic / Digitraffic TMS (REST ja MQTT, CC BY 4.0) |
| Pääväylien liikennemallin tavalliset vuorokausiprofiilit (LAM-pisteiden ajoneuvokohtainen raakadata) | Fintraffic / Digitraffic TMS raw history (CC BY 4.0) |
| Ajoteiden kaistat, kaistojen ajosuunnat, bussikaistat, bussipysäkit, nopeusrajoitukset ja liikennevalot (liikennemalli) | © OpenStreetMap-tekijät (ODbL), Overpass API |
| Pyöräilijöiden ja jalankulkijoiden määrät laskureissa | Espoo WFS `GIS:EcoCounter` |
| Kyytinäkymän pienkartan taustakartta | OpenFreeMap (Positron), © OpenMapTiles, © OpenStreetMap-tekijät (ODbL) |
| Latausasemien sijainnit, pysäköintialueet, -ruudut ja tiet latauspaikkojen ympärillä | © OpenStreetMap-tekijät (ODbL), Overpass API |

Espoon rajapinnoissa on myös tunnuksia vaativia aineistoja, joita ei käytetä:
kaavayksiköt, yleiskaavat, viher- ja katualueet, Espoon oma maaperä-, rakennettavuus-
ja savisyvyyskartta, liito-oravat, johtokartat, vääräväri-ilmakuva, rakennusluvat,
rakennusvalvonnan aineistot sekä rakennusten kattoviivat.

## Huomioita aineistosta

- Rakennusten 3D-mallissa (LOD0) jokaisella rakennuksella on vain yksi korkeus, korkein
  mitattu kohta. Kirkon torni, jalustan päällä oleva tornitalo tai mittausvirhe (esim. nosturi)
  nostaa silloin koko rakennuksen liian korkeaksi; esim. Ahertajantie 4 oli 79 m, vaikka sen
  korkein kattopinta on noin 20 m. Rakennukset, jotka ovat selvästi kerroslukua korkeampia (tai
  yli 25 m ilman kerroslukua), jaetaan LOD2-mallin kattopintojen mukaisiin osiin, joilla kullakin
  on oma korkeutensa (`build_data.py`, `fix_heights`). Vuoden 2026 aineistossa tällaisia oli 208,
  joista 179 jaettiin osiin ja 22:n korkeus rajattiin kerrosluvun mukaan (LOD2-mallia ei
  löytynyt).
- Myös monitasoiset tasakattoiset rakennukset piirtyisivät liian korkeiksi, esim. Dipoli
  (17,5 m koko pohjan alalta) ja Tapiolan keskustan liikerakennukset. Kun koko Espoon LOD2-malli
  käsitellään kattoja varten, rakennus, jonka LOD0-korkeus on yli 3 m ja yli 25 % suurempi kuin
  kattojen pinta-alalla painotettu keskikorkeus, jaetaan kattopintojen mukaisiin osiin
  (`overtall_fix`). Jos osat kattavat alle 80 % pohjasta, korkeudeksi otetaan kattojen
  keskikorkeus ("Korkeus (m, kattojen keskikorkeus)"). Osiin jaettiin 372 rakennusta (Dipoli
  334 osaan) ja keskikorkeuteen laskettiin 36.

- Espoon avoimesta vesialueaineistosta (WFS `GIS:Vesialueet`) puuttuu suuri osa
  merialueesta (noin 100 km² Espoon noin 216 km²:n vesialueista), ja myös Espoon
  Vesistöt-karttakuvasta (WMS `Vesistot`) puuttuu paloja, esimerkiksi suorakulmainen alue
  Haukilahden lahdelta ja venesataman altaat. Vedet tulevat siksi HSY:n maanpeiteaineistosta
  (pelillinen maasto), jossa meri ja sisävedet ovat kokonaisina.

- Espoon WFS tulkitsee BBOX-rajauksen samassa koordinaatistossa kuin `srsName`-tulosteen.
- Kun tuloste pyydetään EPSG:3857:nä, osa rakennusten kärkipisteistä jää ETRS-GK25-
  koordinaateiksi, ja osa on roskaa (INF tai lähellä nollaa). `build_data.py` muuntaa
  GK25-pisteet itse JHS 154 -kaavoilla ja jättää roskapisteet pois.
- Rakennusten vuosi 1900 on aineistossa tuntemattoman vuoden paikka-arvo, joten se jätetään tyhjäksi.
- Rakennusten 3D-mallista (LOD0) puuttuu kokonaisia alueita, esimerkiksi Etelä-Leppävaaran
  ja Laajalahden pientaloalueita. Puuttuvat rakennukset täydennetään rakennusrekisteristä
  (`GIS:Rakennukset`), ja niiden korkeus arvioidaan kerrosluvusta: arvona käytetään mallissa
  olevien saman kerrosluvun rakennusten mitattujen korkeuksien mediaania. Kohteen tiedoissa
  näkyy silloin "Korkeus (m, arvio)".

## Katot

LOD0-mallissa rakennuksella on vain yksi korkeus, joten 3D-rakennukset olisivat tasakattoisia
laatikoita. Espoon tarkemmassa 3D-mallissa (LOD2) on jokaisen katon pinnat, mutta ei valmista
kattotyyppiä (eikä sitä ole rakennusrekisterissäkään; OpenStreetMapissa kattomuoto on vain noin
7 %:lla Espoon rakennuksista). `build_data.py katot` hakee mallin koko Espoon rakennuksille
(653 noin 750 metrin ruutua, noin 2,4 Gt välimuistiin `cache/lod2_ruudut/`). Rakennukselle,
jonka kattopinta-alasta vähintään 15 % on yli 10° kalteva, lasketaan

- räystään korkeus: kattopintojen alin kohta maanpinnasta. Se lisätään rakennusaineistoon
  (`raystas`), ja rakennuksen tiedoissa näkyy "Räystäs (m)".
- kolmioverkko kattopinnoista ja räystään yläpuolisista seinänosista (päätykolmiot, korkeampien
  osien seinät). Pintojen kiertosuunta säilytetään CityGML:n mukaisena (ulospäin), ja katot
  käännetään aina ylöspäin. Seinät jatkuvat 2 m räystään alle ja ovat 3 cm sisempänä kuin
  3D-rakennuksen seinät: selain nostaa katon maastoon hieman eri tavalla kuin MapLibre
  3D-rakennuksen (keskipiste ja korkeusmallin tarkkuus), joten muuten katon ja seinien väliin
  jäisi rinteissä rako.

Kaltevia kattoja on 41 768; 18 425 rakennusta on tasakattoisia tai niiltä puuttuvat kattopinnat,
ja ne näkyvät ennallaan. Verkot ovat tiilinä `public/tiles/katot/14/x/y.bin` (278 tiiltä,
16 Mt, gzip-pakattu binääri; muoto on kuvattu `write_roof_tiles`-funktiossa ja värit
`color_roof_tiles`-funktiossa).

Selain (`public/roofs.js`) lataa lähikuvassa katot lähialueelta (ks. alla) ja piirtää ne
joukkoliikenteen 3D-tasolla. Katto nostetaan rakennuksen keskipisteen maastokorkeudelle samoin
kuin MapLibre nostaa 3D-rakennuksen, ja vielä 25 cm, jottei 3D-rakennuksen tasainen yläpinta
pistä räystäiden kohdalla katon läpi. Piirrettyjen kattojen rakennusten seinät lasketaan
räystään korkeuteen MapLibren feature-state-tilalla (`katto`), joten rakennus, jonka kattoa ei
piirretä, näkyy LOD0-korkeudessaan. Katon väri seuraa rakennusten väritystä hieman tummempana
(luonnollisissa väreissä katolla on oma värinsä), ja kattoa klikkaamalla saa rakennuksen tiedot.

Tiedostossa pinnan kolmiot jakavat kärkipisteitä, ja noin 6 000 rakennuksen kattopinnoissa on
pieniä vinoja tai alaspäin osoittavia kolmioita. Selain antaa siksi jokaiselle kolmiolle omat
kärkipisteet ja kolmion oman normaalin. Yhteinen kärkipiste sai aiemmin viimeksi käsitellyn
kolmion normaalin, jolloin koko lappeen varjostus vääristyi liukuvaksi ja harjakatto näytti
kourulta (esim. rivitalo 1016018534 Kauniaisten rajalla).

## Rakennusten värit

Värityksen vaihtoehto Luonnolliset värit näyttää rakennusten seinät ja katot niiden todellisen
värisinä. Rakennusrekisterissä väriä ei ole, eikä 3D-mallin (LOD2) materiaaliväristä ole apua
(sama oletusharmaa kaikille), mutta mallin jokaisella katto- ja seinäpinnalla on oma
valokuvatekstuuri vuoden 2024 ilmakuvista. `build_data.py rakennusvarit` valitsee rakennukselta
suurimman kaltevan kattopinnan (etelään päin olevia painotetaan) sekä suurimman seinän ja suurimman seinän
sen vastakkaiselta sivulta ja hakee niiden kuvat: 57 629 rakennusta ja 171 499 kuvaa,
ensimmäisellä kerralla noin kaksi ja puoli tuntia (16 hakua kerrallaan). Kuvassa näkyy pinnan
ympäristöäkin, joten pinnan alue rajataan tekstuurikoordinaateista ja tallennetaan enintään 48 px:n
näytteenä välimuistiin `cache/rakennusvarit/`; myöhemmät ajot laskevat värit näytteistä.

Katon väri on pinnan yleisin väri (tiheimmän väriruudun pikselien mediaani), josta on jätetty pois
kasvillisuus (kellanvihreä tai tumma vihreä; kuparikatto jää) ja mustimmat varjot. Ilmakuvissa katot
ovat todellista vaaleampia (yleisimmät värit olivat vaaleanharmaat `#aaa` ja `#999`), joten väri
kerrotaan 0,75:llä. Tasakatot (alle 10° kaltevat pinnat) ovat aina bitumikatteen harmaita
(`#4a4b4d`): niiden väri vaihtelee kuvissa valaistuksen, sepelin ja likaisuuden mukaan ja näyttäisi
kirjavalta. Kokonaan tasakattoiselta rakennukselta (ei räystästä, ks. Katot) ei siksi tallenneta
katon väriä, ja kaltevan katon tasaiset osat väritetään selaimessa kolmioiden normaalin mukaan
(`roofs.js`, maamerkit). Seinissä
haittaavat ikkunat ja auringon ylivalotus: auringon puoleinen seinä on viistokuvissa haalea
(Otakaari 1:n punatiili näkyy itäseinällä vaaleanpunaisena ja varjoisalla länsiseinällä
tummanruskeana). Lämpimän seinän (tiili, punamulta, rappaus) sävy ja kylläisyys otetaan siksi
värikkäimmältä seinältä ja kirkkaus valoisimmalta; kylläisyys kaksinkertaistetaan ja punaista tai
ruskeaa tummennetaan. Neutraali seinä (valkoinen, harmaa betoni) saa valoisimman seinän yleisimmän
värin, joten ikkunat eivät vaalenna sitä. Puiden peittämä seinä jää ilman väriä, mutta kokonaan
vihreä katto (esim. maalattu pelti) säilyy vihreänä. Värit ovat arvioita: esimerkiksi Otakaari 1
on harmaanruskea eikä punainen, koska kuvissa sen tiili on haalea.

Värit tallennetaan rakennusaineistoon (`seina`, `katto`), kattotiiliin ja maamerkkien malleihin;
ne ovat 57 456 rakennuksella (seinä 56 887, kalteva katto 44 346; kattoväri käytössä 42 890
rakennusosalla, ja 41 768 kaltevakattoisesta rakennuksesta 502 jää ilman). Värittömät rakennukset
(esim. rekisteristä täydennetyt) saavat yleisimmät sävyt, vaalean beigen seinän ja tummanharmaan
katon. Värit pyöristetään 16 tasoon kanavaa kohden (`#rgb`, 4 096 sävyä), jolloin samat arvot
toistuvat tiilissä ja pakkautuvat: rakennustiilet kasvavat värien takia noin 1,3 Mt eli 10 %
(13,1 → 14,4 Mt; tarkoilla väreillä koeajossa noin 35 %). 3D-mallin pisteet ovat Web Mercatorin
metreinä, joten pinnan kaltevuus lasketaan vasta, kun vaakamitat on muunnettu maaston metreiksi
(Espoossa kerroin noin 0,5); muuten loivat harjakatot näyttäisivät tasakatoilta.

MapLibren 3D-rakennuksella on yksi väri, joten tasaisen katon väri piirretään 30 cm paksuna
laattana rakennuksen yläpinnan päälle (taso `rakennukset-katto`, vain luonnollisissa väreissä).
Rakennuksella, jonka kalteva katto piirretään (`roofs.js`), laatta on litteä ja rakennuksen
sisällä 1 m korkeudessa: MapLibre jatkaa 3D-rakennuksen seiniä 10 m maan alle, jos pohjan
korkeus on 0, jolloin laatan seinät osuisivat rakennuksen omiin seiniin ja seinien alaosa välkkyisi.

## Lähialue ja sujuvuus

Lähikuvassa (zoom ≥ 14) 3D-rakennukset piirretään vain näkymän keskipisteen ympäriltä: säde
pienenee liukuvasti 4 km:stä zoomaustasolla 14 (2,8 km tasolla 15) 2 km:iin tasolla 16 ja
lähempänä (`layers.js`, `detailRadius`). Katot piirretään enintään 2,5 km:n päähän, koska
kauempana ne eivät juuri erotu; kauempana rakennukset näkyvät LOD0-korkeudessaan, ja säteen
ulkopuolella näkyy vain maaston pinta. Rakennusten suodatin
(MapLibren `distance`-lauseke) vaihdetaan vasta, kun näkymä on siirtynyt neljänneksen säteestä,
koska MapLibre käsittelee rakennustiilet silloin uudelleen. Liikkuvat ajoneuvot ja virtaus
piirretään noin 30 kertaa sekunnissa; karttaa liikutettaessa MapLibre piirtää täydellä
nopeudella.

Lähempänä kuin zoomaustaso 17 rakennukset ovat suurennettuja tason 15 tiiliä. Jos niiden kohdan
korkeusmalliruutu latautuu vielä, MapLibre (4.7) käyttää yläruutua mutta hakee korkeuden koko
yläruudun alueelta eikä ruudun omasta osasta. 3D-rakennus sai silloin toisen kohdan korkeuden ja
välähti hetkeksi ilmaan tai maan alle (keskimäärin noin 11 m, enimmillään noin 40 m korostettuna).
`app.js` (`fixTerrainLookup`) laskee hakumatriisin uudelleen käytetyn yläruudun mukaan.

MapLibre ei hae epäonnistunutta tiiltä uudelleen, vaan ruutu jää tyhjäksi niin kauan kuin se on
näkyvissä. Kun kone heräsi lepotilasta ja verkko oli hetken poikki, 3D-rakennuksista näkyivät
siksi vain katot (`roofs.js`) räystään korkeudella ilmassa. Vektori- ja korkeusmallitiilten haku
yritetään verkkovirheessä ja palvelimen virheessä uudelleen 1, 2, 4 ja 8 s:n päästä (`app.js`,
`fetchTile`), ja yhä epäonnistuneet tiilet haetaan uudelleen, kun verkko palaa, sivu tulee
näkyviin ja puolen minuutin välein (`reloadErroredTiles`).

### Automaattinen laatutaso

Hitailla koneilla (vähätehoiset kannettavat, puhelimet) kartta kevennetään itsestään
(`public/laatu.js`). Sivu mittaa 2 sekunnin jaksoina 10 sekunnin välein, kuinka tiheään selain
ehtii piirtää ruutuja. Jos ruutujen välin mediaani on kahdella peräkkäisellä jaksolla yli 30 ms
(alle noin 33 ruutua sekunnissa), laatu laskee yhden tason:

| Taso | Kuvan tarkkuus | Muuta |
|---|---|---|
| 0 | näytön oma (esim. 2× tai 3×) | |
| 1 | enintään 2× | vaikuttaa vain puhelimiin ja muihin yli 2× näyttöihin |
| 2 | enintään 1,5× | |
| 3 | 1× | ajoneuvot ja pisarat noin 20 ruutua sekunnissa (kaukaa 10); reunojen pehmennys pois seuraavalla käynnillä |

Tasot, jotka eivät näytöllä muuta mitään (esim. tarkkuuden raja 2× tavallisella näytöllä),
ohitetaan. Taso ei nouse saman käynnin aikana. Saavutettu taso muistetaan selaimessa
(`localStorage`), ja seuraava käynti alkaa yhtä tasoa ylempää, jottei tilapäinen kuorma jää
pysyväksi. Mittausta ei käytetä, kun sivu on taustalla tai ikkuna peitossa (selain harventaa
silloin ruutuja itse). Tason vaihto näkyy selaimen konsolissa, ja nykyisen tason näkee komennolla
`espooQuality.level`. Osoitteen kysely `?laatu=0`…`?laatu=3` lukitsee tason testausta varten,
esimerkiksi `http://localhost:8766/?laatu=3`.

Vertailukohta (M2 Pro, 2× tarkkuus): ruutu vie noin 5 ms suoritinta ja 5 ms näytönohjainta,
josta 3D-maasto on suurin osa ja sadetutka noin 1 ms. Tällainen kone pysyy tasolla 0.

## Joukkoliikenne reaaliajassa

Selain tilaa sijainnit suoraan HSL:n ja Digitrafficin MQTT-palveluista (`public/transit.js`),
eikä niihin tarvita avainta tai välityspalvelinta. Kartalle otetaan ajoneuvot, jotka ovat
Espoossa tai Kauniaisissa tai enintään 300 metrin päässä niiden rajasta.

- Ajoneuvot näytetään noin kaksi sekuntia (Digitrafficin junat yhdeksän sekuntia) todellista
  sijaintia jäljessä. Näin liike voidaan laskea tunnettujen sijaintien väliltä monotonisella
  kuutiollisella interpoloinnilla, ja lopuksi se vielä pehmennetään. Ajoneuvojen ja selaimen
  kellojen ero arvioidaan hitaasti kaikista viesteistä, jottei arvion muutos nytkäytä ajoneuvoja.
  Osa viesteistä saapuu kymmeniä sekunteja myöhässä (ajoneuvo lähettää katkoksen aikana kertyneet
  sijainnit). Niiden ryöppy siirsi arviota puoli sekuntia kerralla, ja lähes kaikki liikkuvat bussit
  hyppäsivät samalla hetkellä 3–4 m taaksepäin (90 sekunnissa viisi kertaa). Arvion alkuarvo on
  siksi 15 ensimmäisen viestin mediaani, ja yksittäinen viesti siirtää sitä painollaan enintään
  250 ms:n verran.
- Bussin ja raitiovaunun piirretty liike seuraa näin laskettua reittiä rajatulla kiihtyvyydellä
  (raitiovaunu raidetta pitkin: nopeus pidetään raiteen suuntaisena, ja reitin raidetta suositaan,
  jottei vaunu jatka vaihteessa suoraan toiselle haaralle, kun reitti kääntyy): nopeus seuraa
  reitin nopeutta (aikavakio 150 ms), ja ero reittiin kurotaan enintään nopeudella, jolta ehtii
  jarruttaa 1 m/s²:n hidastuvuudella, joten ajoneuvo ei mene ohi. Kiihdytys on enintään 2,5 m/s²,
  jarrutus 4 m/s² ja sivuttain (kaarteet) 4 m/s². GPS-sijainnin hyppy, myöhässä tullut sijainti tai
  kaistan vaihto näkyy siksi pehmeänä hidastuksena tai kiihdytyksenä eikä nykäyksenä. Taaksepäin ei
  liikuta, ellei reittikin kulje taaksepäin (pääteasemalla kääntyvä raitiovaunu), ja yli 50 metrin
  ero (katkos) siirtää ajoneuvon heti kohdalleen. Siirretyn ajoneuvon nopeus on enintään viimeisten
  sijaintien suurin ilmoitettu nopeus (sen puuttuessa sijaintien välien mediaani, jota yksittäinen
  GPS-hyppy ei nosta) + 3 m/s ja enintään 30 m/s, sillä reitti voi katkoksessa hypätä. Jos seuraava
  sijainti viipyy, reittiä jatketaan entiseen suuntaan hidastaen tasaisesti pysähdyksiin viidessä
  sekunnissa (matka on 2,5 sekunnin verran entisellä nopeudella). Aiemmin
  reitti pysähtyi 2,5 sekunnin jälkeen kuin seinään, jolloin moottoritienopeudesta jarruttava bussi
  ajoi pahimmillaan yli 50 metriä ohi ja siirrettiin takaisin.
- Vaunut seuraavat keulan kulkemaa reittiä, joten nivelraitiovaunut ja junat kaartavat.
- Junien ja raitiovaunujen korkeus saa muuttua kuljettuun matkaan nähden vain radan suurimman
  kaltevuuden verran (rautatie 2,5 %, raitiotie 7 %). Korkeusmallin äkkinäiset muutokset
  ovat silloin virheitä eivätkä heiluta junaa, ja vaunut kulkevat keulan reitille tallentuneita
  korkeuksia pitkin. Näkymän ulkopuolella, yleiskuvassa ja kallistetun näkymän kaukaisessa osassa
  korkeusmallista on ladattuna vain karkeita ruutuja (esim. Keilaniemen ja Otaniemen raiteilla
  maanpinta jopa 9 m liian matalalla). Kun keulan ja reitin hännän kohdalle latautuu tarkempi
  ruutu, keulan ja reitin korkeudet haetaan heti uudelleen samalla kaltevuusrajalla, jottei
  asemalla seisova raitiovaunu tai juna jää osin maan alle. Uuden tai pääteasemalla kääntyvän
  ajoneuvon reitin korkeudet tulevat samoin maanpinnasta.
- Junat, metrot ja raitiovaunut pidetään raiteilla (`public/rails.js`). Sijainti siirretään
  lähimmälle samanlajiselle raiteelle, ja edellisellä raiteella pysymistä suositaan, jottei juna
  hypi rinnakkaisten raiteiden välillä. OpenStreetMap jakaa raiteen moneen peräkkäiseen osaan, ja
  osan päästä jatkava osa on samaa raidetta. Aiemmin ajoneuvo jäi hetkeksi osan päähän ja hyppäsi
  sitten seuraavaan, jopa 3 m kerralla; simuloidussa ajossa yli metrin hyppyjä oli 100 kertaa
  nykyistä enemmän. Uuden junan vaunut asetetaan heti raidetta pitkin.
- Raitiovaunu kulkee kaksiraiteisella osuudella menosuunnan oikeanpuoleisella raiteella. Raiteiden
  väli (mediaani noin 3,2 m) on GPS-sijainnin tarkkuutta pienempi, joten lähin raide oli noin puolet
  ajasta vastaantulijoiden. Raideverkkoa ladattaessa raitiotien raideosuuksille päätellään
  kulkusuunta: osuus, jonka vieressä (2,4–5,5 m) on rinnakkainen raide vain toisella puolella, on
  kaksiraiteisen osuuden raide, jota kuljetaan siihen suuntaan, jossa pari on vasemmalla.
  Yksiraiteisella osuudella, raiteiden välisissä vaihteissa ja sivuraiteen kohdalla (rinnakkaisia
  raiteita kummallakin puolella) suuntaa ei ole. Vastaantulijoiden raide on sijaintia kiinnitettäessä
  8 m kauempana kuin todellisuudessa. Menosuunta tulee vaunun liikkeestä (sijainnista noin kaksi
  sijaintia aiemmin, kun vaunu on liikkunut vähintään 6 m); seisovalle jää edellinen, joten se ei
  vaihda raidetta pysäkillä. HFP:n suunta on kaksisuuntaisen raitiovaunun korin suunta: toisesta
  ohjaamosta ajettaessa se on vastakkainen kulkusuuntaan (esim. vaunu 00613 ilmoitti 280°, kun se
  kulki itä-kaakkoon), joten sitä käytetään vain ennen ensimmäistä liikettä. Suunta ei tule
  piirretystä reitistä: ensimmäisessä versiossa se tuli, ja raiteen vaihto käänsi reitin hetkeksi
  poikittain, jolloin vaunu saattoi välkkyä raiteelta toiselle. Kohinaisilla sijainneilla (keskihajonta 2–5 m) oikea raide valitaan
  99 %:ssa kohdista, ja simuloidussa ajossa Espoon raitiotiellä vaunu ei vaihtanut raidetta
  sivuttain kertaakaan.
- Bussit kulkevat ajoradan oikealla puolella (`public/roads.js`). HFP:n GPS-sijainti on usein tien
  keskellä tai vastaantulevien kaistalla (noin viidesosa sijainneista on keskilinjan väärällä
  puolella), joten jokainen sijainti siirretään sivusuunnassa lähimmälle menosuuntaan sopivalle
  OpenStreetMapin ajotielle menosuunnan oikeanpuoleisimman kaistan keskelle. Kaistan paikka
  keskilinjasta on laskettu valmiiksi kummallekin suunnalle tien kaistamäärästä samoin kuin pelillisen
  maaston kaistaviivat (`public/data/ajotiet.json`, `python3 scripts/build_data.py ajotiet`), joten
  bussi on piirrettyjen viivojen välissä. Kaksisuuntaisella tiellä se on noin puolen ajoradan
  puolikkaan päässä keskilinjasta (kaistan leveys pääteillä 3,25–3,75 m, kaduilla 3 m), ja
  yksisuuntaisella ajoradalla (moottoritiet, erilliset ajoradat, rampit, kiertoliittymät) kaistamäärän
  mukaan lähellä keskilinjaa tai sen kohdalla. Bussikaistat ovat oikeassa reunassa, joten ne tulevat
  tästä mukaan. Pysäkin kohdalla (HFP:n `stop`) bussi saa olla enintään 3 m kaistaa oikeammalla, jos
  GPS-sijainti on siellä (pysäkkitasku).
- OSM:ssä ramppi erkanee pääväylän keskilinjalta ja yhtyy siihen, vaikka kaista jatkuu pääväylän
  oikeaan reunaan. Siksi yksisuuntaisen tien alussa ja lopussa kaistan paikka on sama kuin tiellä,
  jolta se jatkuu tai jolle se yhtyy (alle 30° kulmassa), ja se muuttuu tasaisesti 80 metrin matkalla.
  Samoin tasoittuu kaistamäärän muutos yksisuuntaisen ajoradan osien välillä.
- Tie valitaan etäisyydestä kaistan kohtaan. Poikittainen tie (risteävä katu) ja muu kuin edelliseen
  yhtyvä tie (rinnakkaiset tiet ja ajoradat) ovat huonompia, eikä yksisuuntaista tietä valita väärään
  suuntaan. Menosuunta on HFP:n suunta; seisova bussi pitää edellisen suuntansa, jottei se vaihda
  puolta pysäkillä. Ajoradalla tai enintään 4 metrin päässä sen reunasta oleva sijainti siirretään
  kokonaan, ja siitä siirto pienenee niin, että yli 12 metrin päässä (esim. varikot ja terminaalit,
  joiden teitä ei ole aineistossa) bussi on GPS-sijainnissaan. Mukana ovat ajotiet ja huoltotiet,
  joilla on bussilupa. Espoon bussien sijainneista noin 93 % kohdistuu tielle.
- Siirto tehdään vastaanotettuihin sijainteihin ennen interpolointia, joten liike niiden välillä pysyy
  yhtä tasaisena kuin ennen. Kun tie vaihtuu (risteykset, rampit, kaistamäärän muutos), uuden ja
  edellisen tien kaistan ero häipyy noin 25 metrin matkalla tai kolmessa sekunnissa, joten bussi ei
  nytkähdä. Samalla tiellä bussi pysyy kaistan kohdalla, eikä GPS-sijainnin heilunta näy.
- Jos raiteilla kulkevan sijainti katkeaa, liikettä jatketaan raidetta pitkin viimeisellä
  nopeudella enintään 90 sekuntia. Lähijunat, metrot ja raitiovaunut jarruttavat seuraavalle
  asemalle tai pysäkille ja jäävät sinne odottamaan; kaukojunat eivät pysähdy jokaisella asemalla,
  joten niitä vain jatketaan. Juna ei myöskään peruuta, jos myöhässä tullut sijainti on hieman
  jäljessä.
- Kahden tai kolmen yksikön lähijunassa jokainen yksikkö lähettää oman sijaintinsa samalla
  vuorolla. Ne näytetään yhtenä pitkänä junana, jonka keula on edimmäisen yksikön kohdalla.
- HSL:n lähijunat tulevat HFP-syötteestä, joten Digitrafficista otetaan vain kauko- ja tavarajunat.
- Metro kulkee Espoossa tunnelissa. Junat piirretään läpikuultavina tunneliputkien sisään
  yhdelle tasolle (−15 m N2000) maanpinnan muodoista riippumatta. Ne näkyvät myös suoraan
  ylhäältä katsottaessa, koska maanalaiset kohteet piirretään ilman kartan syvyysrajausta. Metro ja tunnelit piirretään ennen rakennuksia ilman syvyystestiä, joten ne
  näkyvät maaston läpi, mutta rakennukset peittävät ne.
- Metron sijainti tulee kulunvalvonnasta, ja se päivittyy noin 50 metrin askelin 2,5–3 sekunnin
  välein; välissä syöte toistaa edellistä sijaintia. Toistot ohitetaan (liikkuva juna samassa
  paikassa), ja metro näytetään seitsemän sekuntia jäljessä, jotta liike voidaan laskea askelten
  väliltä tasaiseksi.
- Kaukaa katsottaessa ajoneuvot ovat pisteitä, jotka piirretään joka ruudussa samasta tasoitetusta
  sijainnista kuin mallit, joten nekin liikkuvat pehmeästi. Kun kulkusuunta tiedetään, pisteessä on
  terävä kärki menosuuntaan (myös aluksilla, joiden keulan suunta tiedetään); arvattua suuntaa
  (esim. juuri ilmestynyt kaukojuna) ei näytetä.
- Linjanumerot ovat karttakuvan päällä olevia läpikuultavia elementtejä, joita siirretään joka
  ruudussa ajoneuvon mukana.
- Lähikuvassa tilataan vain näkymän ympäristön HFP-ruudut. Taustalle jääneen välilehden
  yhteydet suljetaan 30 sekunnin kuluttua.

### Kyytinäkymä

Bussia, raitiovaunua, lähi- tai kaukojunaa, metroa tai matkustaja-alusta (lautat) klikkaamalla
hypätään sen kyytiin (`public/ride.js`): kartta siirtyy noin puolessatoista sekunnissa
seuraamaan kulkuneuvoa yläpuolelta. Kulkuneuvo pysyy näkymässä paikallaan hieman keskikohdan
alapuolella (yläreunassa täyte 30 % näkymän korkeudesta, joten edessä näkyy enemmän), menosuunta on
aina ylöspäin ja kallistus alussa 45°. Zoomaus on alussa 17 (noin 350 m näkymän leveydeltä). Tavarajunien,
lentokoneiden ja latausautojen klikkaus avaa tiedot kuten ennenkin. Kulkuneuvon tiedot ja
Lopeta seuranta -nappi ovat kapeassa, läpikuultavassa laatikossa oikeassa yläkulmassa, jossa kartan
navigointinapit ovat seurannan ajan piilossa; paneeli on yhtä läpikuultava (`--bg-glass`).

- Kartan kohteet ovat seurannan aikana klikattavissa kuten muutenkin: rakennusten tiedot,
  aineistojen kohteet, purot ja muiden kulkuneuvojen tiedot. Toisen julkisen kulkuneuvon klikkaus
  vaihtaa seurattavaa.
- Näkymä asetetaan joka ruudussa (`jumpTo`) samassa vaiheessa, kun ajoneuvot siirretään, joten
  kulkuneuvo ei heilu näkymässä. Kulkusuunnan muutokset pehmennetään, jotta sijaintien kohina ei
  käännä karttaa. Leveällä näytöllä avoin paneeli otetaan huomioon, ja kulkuneuvo pidetään
  näkyvän osan keskellä.
- Leveällä näytöllä (vähintään 701 × 520 px) oikeassa alakulmassa on seurannan ajan pienkartta
  (`public/pienkartta.js`). Se näyttää suoraan ylhäältä, pohjoinen ylöspäin, kauempaa (zoom 12,
  noin 2,5 km leveydeltä), missä mennään. Kulkuneuvo on keskellä sen värisenä nuolena menosuunnan
  mukaan, ja kuljettu matka kyydin alusta näkyy viivana. Pienkartan zoomausta voi muuttaa hiiren
  rullalla (tasot 9–15). Taustakartta on OpenFreeMapin Positron (OpenStreetMap). Pienkartta
  luodaan vasta ensimmäisessä kyydissä, ja sen näkymää siirretään enintään 10 kertaa sekunnissa.
- Zoomataan hiiren rullalla, kahden sormen nipistyksellä tai +/− -näppäimillä (14,5–19), ja
  kameraa kallistetaan vetämällä hiirellä (napin pohjassa) ylös tai alas: ylös vetäminen
  kallistaa kohti horisonttia kuten kartan omassa kallistuksessa (0,5° pikseliltä, 0–80°).
  Paikallaan painettu nappi on edelleen klikkaus. Kartan omat eleet pysäyttäisivät joka
  ruudussa asetettavan näkymän, joten raahaus, kierto, kallistus, kartan oma zoomaus ja
  navigointinapit ovat seurannan ajan pois päältä, ja zoomaus ja kallistus tehdään `ride.js`:ssä.
- 45°:tta jyrkemmin kallistetaan vain niin pitkälle, että kamera on vähintään 40 m kulkuneuvon
  yläpuolella (kameran etäisyys keskipisteestä riippuu zoomauksesta ja näkymän korkeudesta):
  esimerkiksi 760 px korkeassa näkymässä zoomauksella 17 kallistus voi olla 80°, mutta 19:llä
  noin 62°. Zoomattaessa lähemmäs kallistus laskee rajaan ja palaa loitonnettaessa.
- Metro kulkee maan alla, ja se näkyy läpikuultavana kuten muutenkin. Metrotunnelien sisäpuoli
  (`public/metrotunnel.js`) piirretään vain, jos kamera on maan alla; se on jäänyt aiemmasta
  katutason kyytinäkymästä. Seurannassa kameran korkeusraja pitää sen maan yläpuolella
  tavallisissa maastonmuodoissa.
- "Lopeta seuranta" tai Esc nostaa kameran hieman ylemmäs kulkuneuvon nykyiseltä kohdalta
  (1,5 zoomaustasoa, suunta ja kallistus ennallaan), ja kartta jää siihen. Osoiterivin näkymä pysyy
  seurannan ajan siinä, josta kyytiin hypättiin, ja päivittyy lopetettaessa. Paneelin paikkanapit päättävät seurannan heti. Jos kulkuneuvo katoaa
  datasta (vuoro päättyy, ajoneuvo ajaa Espoon ulkopuolelle tai sijainti ei päivity), näkymä jää
  sen viimeiseen sijaintiin ja palkki kertoo seurannan päättyneen. Seurattavan ajoneuvon HFP-ruutu
  pysyy tilattuna, vaikka näkymä siirtyisi toiseen ruutuun.
- Kapealla näytöllä paneeli painetaan alas seurannan ajaksi. Kun liikettä vähennetään
  (`prefers-reduced-motion`), kartta siirtyy seurantaan ja takaisin ilman siirtymää.

## Oma sijainti

Kartan painikkeiden alla oleva "Seuraa sijaintiani" -painike (`public/sijainti.js`) kysyy selaimelta
sijainnin (Geolocation API, tarkka paikannus) ja keskittää kartan siihen. Seurannan alkaessa
zoomataan vähintään tasolle 16,5; kallistus pysyy ennallaan. Sijainti toimii vain https-yhteydellä
(Netlify) tai paikallisesti (`localhost`).

- Sijaintia merkitsee sininen piste, jonka ympärillä on tarkkuusympyrä maan pinnassa (säde on
  selaimen ilmoittama tarkkuus). Jos uutta sijaintia ei ole tullut 30 sekuntiin, piste harmaantuu.
- Kun laite kertoo suuntansa (kompassi), kartta on seurannan aikana aina siihen suuntaan, johon
  laite osoittaa, myös paikallaan ja liikkuessa. iOS antaa suunnan valmiina
  (`webkitCompassHeading`), ja iPhone kysyy siihen luvan painikkeen painalluksella. Muilla
  (Android) suunta lasketaan laitteen asennosta (`deviceorientationabsolute`): vaakatasossa
  suunta on näytön yläreunan suunta, myös sivuttain kallistettuna, ja pystyssä takapinnan suunta
  kuten kameralla katsoessa. Vaakanäytössä yläreunana on laitteen kylki. Kompassi näyttää
  magneettisen pohjoisen, joten suuntaan lisätään Espoon eranto, noin 11° itään (WMM2025, 2026).
- Ilman kompassia kartta kääntyy menosuuntaan, kun liikutaan vähintään 1 m/s. Suunta on
  paikantimen kulkusuunta. Jos selain ei kerro sitä, suunta lasketaan peräkkäisistä sijainneista,
  kun siirtymää on kertynyt vähintään 8 m (tai puolet tarkkuudesta). Yli 50 m:n epätarkkuudella
  suuntaa ei lasketa. Paikallaan kartan suunta pysyy silloin ennallaan.
- Kääntyminen pehmennetään (kompassin lukemat 120 ms ja kartan kääntö 350 ms aikavakiolla).
  Kartta alkaa kääntyä vasta yli 1,5°:n erosta ja pysähtyy alle 0,3°:n eroon, jottei kompassin
  pieni värinä liikuta karttaa jatkuvasti.
- Pisteen edessä oleva nuoli näyttää saman suunnan kuin kartta: kompassin tai menosuunnan. Nuolen
  kulma näytöllä lasketaan maastossa sen suunnassa olevasta pisteestä, joten se osoittaa oikein
  kallistetussakin näkymässä.
- Merkki liukuu uuteen sijaintiin tasaisesti sijaintien välisessä ajassa (0,25–2 s). Seurannassa
  näkymä asetetaan joka ruudussa (`jumpTo`) merkin kohdalle ja pehmennettyyn suuntaan, joten merkki
  pysyy keskellä ja kartta kääntyy sujuvasti. Näkymää ei aseteta, jos mikään ei muutu, eikä
  ennen kuin kartan tyyli on ladattu.
- Zoomaus (rulla, nipistys, +/−), kallistus ja kierto eivät katkaise seurantaa: zoomaus tehdään
  seurannan ajan näkymän keskipisteen ympäri, ja eleen aikana (sekä 0,4 s rullan tai näppäimen
  jälkeen) näkymää ei aseteta, koska se katkaisisi eleen. Eleen jälkeen sijainti palautetaan
  keskelle. Kun karttaa siirtää selvästi sivuun, seuranta jää taustalle: merkki pysyy ja painike
  keskittää näkymän taas sijaintiin. Seurannan aikana painike lopettaa sijainnin käytön.
- Kulkuneuvon kyytiin hypättäessä kyytinäkymä ohjaa karttaa ja sijainnin seuranta jää taustalle.
- Kapealla näytöllä paneeli painetaan alas seurannan alkaessa.
- Jos lupa evätään, sijaintia ei saada tai se on kartta-alueen ulkopuolella, painikkeiden viereen
  tulee ilmoitus ja seuranta päättyy.

## Kelikamerat

Fintrafficin tieliikenteen kelikamerat näkyvät kartalla kameramerkkeinä zoomaustasolta 10 alkaen
(`public/kelikamerat.js`, taso Kelikamerat). Merkit ovat kaukaa katsottaessa pieniä ja suurenevat
lähennettäessä. Sijainnit haetaan kerran Digitrafficin asemaluettelosta
(`https://tie.digitraffic.fi/api/weathercam/v1/stations`, koko Suomi noin 40 kt), ja mukaan otetaan
keruussa olevat kamerat Espoon rajan sisältä (sama raja kuin ajoneuvoilla, `espoo_raja.geojson`;
44 kameraa, joista kaksi aivan rajalla). Kuvia ei ladata etukäteen: kameraa klikkaamalla aukeaa
ikkuna, johon haetaan aseman nimi ja kuvasuuntien nimet (`/stations/{id}`) sekä kuvausajat
(`/stations/{id}/data`), ja kuvasuunnat näytetään pikkukuvina
(`https://weathercam.digitraffic.fi/{kuvasuunta}.jpg?thumbnail=true`). Pikkukuvasta aukeaa
täysikokoinen kuva (1280 × 720) koko näkymän päälle; Esc, taustan klikkaus tai sulkunappi sulkee
sen. Kamerat ottavat kuvan noin 10 minuutin välein, joten avoinna olevat kuvat päivitetään samassa
tahdissa. Vain alle 15 minuuttia vanhat kuvat näytetään: ikkunassa ovat vain tuoreet kuvasuunnat,
ja kartalla näkyvät (vihreinä) vain asemat, joilla on vähintään yksi tuore kuva. Kaikkien asemien
kuvausajat haetaan kahden minuutin välein yhdellä pyynnöllä (`/stations/data`, noin 20 kt), ja
merkit tulevat näkyviin ensimmäisen haun jälkeen. Rajapinnat sallivat selaimen suorat haut (CORS),
ja pyynnöissä on Digitrafficin suosittelema `Digitraffic-User`-otsake. Kamerat toimivat myös kyytinäkymän seurannassa.

## Liikennelaskurit

Taso Liikennelaskurit (`public/liikennelaskurit.js`) näyttää laskentapisteet merkkeinä
zoomaustasolta 10 alkaen ja tasolta 13 lähempää merkin alla määrän.

- **Autot:** Fintrafficin LAM-pisteet (Digitraffic TMS). Sijainnit haetaan kerran asemaluettelosta
  (`https://tie.digitraffic.fi/api/tms/v1/stations`), ja mukaan otetaan keruussa olevat pisteet
  Espoon rajan sisältä (sama raja kuin kelikameroilla; 32 pistettä, mm. Turunväylä, Länsiväylä,
  Kehä I ja Kehä II). Kaikkien pisteiden viimeisimmät arvot haetaan ensin yhdellä haulla
  (`/stations/data`, noin 145 kt), ja sen jälkeen ne tulevat MQTT-syötteestä
  (`wss://tie.digitraffic.fi/mqtt`, aiheet `tms-v2/{piste}/{anturi}`) sitä mukaa kuin piste mittaa:
  useimmat minuutin, osa viiden minuutin välein. Syötettä kuunnellaan vain tason ollessa päällä.
  Jos syötteestä ei tule kolmeen minuuttiin mitään, arvot haetaan uudelleen.
  Merkin alla on molempien suuntien ajoneuvomäärä tuntia kohden (viimeisen viiden minuutin määrä,
  anturit `OHITUKSET_5MIN_LIUKUVA_SUUNTA1/2`). Väri kertoo sujuvuuden hitaamman suunnan mukaan:
  keskinopeus prosentteina vapaan liikenteen nopeudesta (`KESKINOPEUS_5MIN_LIUKUVA_SUUNTA*_VVAPAAS*`):
  yli 90 % vihreä, 75–90 % keltainen, 50–75 % oranssi ja alle 50 % punainen. Suuntaa, jolla on alle
  60 ajoneuvoa tunnissa, ei käytetä, koska sen nopeus on yksittäisten autojen nopeus. Yli 20 minuuttia
  vanha mittaus on harmaa. Merkkiä klikkaamalla aukeaa ikkuna, jossa on suunnittain nykyinen määrä
  ja keskinopeus, sujuvuus ja edellisen tasatunnin määrä; ikkuna päivittyy minuutin välein.
- **Pyöräily ja jalankulku:** Espoon kaupungin liikennelaskurit (WFS `GIS:EcoCounter`, 9 laskuria).
  Luvut päivittyvät kerran vuorokaudessa: merkin alla on eilinen pyöräilijöiden määrä, ja ikkunassa
  ovat eilinen päivä, kuluva kuukausi, kuluva vuosi ja edellinen vuosi. Jalankulkijat lasketaan vain
  osassa laskureista. Kuormittunut WFS vastaa joskus tyhjällä kokoelmalla, joten tyhjä vastaus
  haetaan kerran uudelleen.

LAM-pisteiden mittaukset tulevat yhteisestä syötteestä (`public/lam.js`), jota käyttävät sekä
laskurit että liikennemalli: yksi MQTT-yhteys tilaa niiden pisteiden anturit, joita
jompikumpi kulloinkin tarvitsee, ja suljetaan, kun kumpikaan ei tarvitse.

## Autoliikenne (mallinnettu)

Lähikuvassa (zoomaustaso 15 ja lähempää) kaikilla ajoteillä ajaa mallinnettuja autoja kartan
keskipisteen ympärillä 1 km:n säteellä, kuten metsissä on 3D-puita (`public/liikennemalli.js`; pois
paneelista Rakennukset → Autoliikenne (mallinnettu) tai osoitteella `?autot=0`). Pääväylien määrät ja nopeudet
perustuvat Fintrafficin LAM-pisteiden mittauksiin ja katujen määrät Espoon liikennemääriin, joita
lähimpien LAM-pisteiden poikkeama tavallisesta ohjaa; yksittäiset autot eivät ole todellisia.
Lisäksi HSL:n bussit mittaavat nopeutta: bussin reaaliaikainen nopeus pysäkkien, valojen ja liittymien
ulkopuolella ohjaa ajoradan ja sen jatkeiden nopeutta (ks. Bussit nopeusmittareina).
Autoa klikkaamalla näkee ajoradan mallinnetun määrän, tavallisen määrän samaan aikaan, keskinopeuden,
lähimmän mittauksen ja bussien mukaisen nopeuden; paneelissa näkyy autojen määrä ja kuinka paljon
liikennettä on nyt tavalliseen verrattuna.

- **Tieverkko** (`python3 scripts/build_data.py liikennemalli` → `public/data/liikennemalli.json`,
  3,2 Mt, pakattuna noin 0,9 Mt): OpenStreetMapin ajotiet Espoossa suunnattuina ajoratoina (23 689):
  moottori- ja kantatiet (`motorway`, `trunk`: Länsiväylä, Turunväylä, Kehät I–III, 566), niiden
  rampit (836), pää- ja kokoojakadut (`primary`, `secondary`, 4 351), muut kadut (`tertiary`,
  `unclassified`, 5 718) ja asuntokadut (`residential`, `living_street`, 12 218) kaistamäärineen
  (kaduilla oletuksena yksi kumpaankin suuntaan), kaistan leveyksineen, nopeusrajoituksineen
  (oletus luokan mukaan, esim. asuntokatu 30 km/h), siltoineen ja liikenneympyröineen (613).
  Huoltotiet ja ajoneuvoilta kielletyt eivät ole mukana. Bussikaista (`bus:lanes`, `psv:lanes`,
  `lanes:bus`, `lanes:psv`, `busway=lane`; kaistakohtainen tieto ratkaisee) ei ole muun liikenteen
  kaista: OSM:n kaistamäärästä vähennetään ajoradan oikean reunan bussikaistat, ja 82 bussikaistallista
  ajorataa merkitään. Väylät katkaistaan solmuihin, joissa ne yhtyvät muihin
  ajoteihin. Umpikujan pää siirretään taaksepäin (32 umpikujaa, keskimäärin 7 m), jos henkilö- tai
  pakettiauton U-käännös osuisi siinä rakennukseen, ja alle 10 m:n umpikujan pätkä, jossa käännös ei
  mahdu (esim. kadun pää pihatien liittymän jälkeen), jätetään pois (13). Liittymissä kaistat
  kytketään säännöillä: pääväylän kaistat jatkuvat vasemmasta reunasta kohdistettuina, joten oikealle lisätty kiihdytys- tai hidastuskaista alkaa ja päättyy
  oikealla; oikealle erkaneva ramppi saa tulijan oikeanpuoleisimmat kaistat ja oikealta liittyvä
  ramppi lähtijän oikeanpuoleisimmat (tien puoli katsotaan 25 metrin päästä solmusta). Pääsuunta
  säilyttää kaistansa, vaikka vasemmalle erkanevalla tai liittyvällä olisi yhtä monta kaistaa kuin
  tulijalla (erillisten ajoratojen risteyksen välikaista), ja jatko, jolle ei jäisi kaistaa (esim.
  yksikaistainen katu, jolta lähtee monta suuntaa samalle puolelle), jakaa reunakaistan, joten
  jokaiselta ajoradalta pääsee eteenpäin. Kaistojen ajosuunnat (`turn:lanes`, noin neljäsosalla
  pääväylistä ja pääkaduista) rajaavat kytkentää: esimerkiksi Otaniemessä Kehä I:n kaksi vasenta
  kaistaa kääntyvät ja kaksi oikeaa jatkavat suoraan. Risteykseen levenevällä tiellä tulijan kaistat
  jatkuvat suoraan ajavien kaistoille, ja kääntymiskaistat alkavat niiden vierestä (Otaniemessä
  Kehä I:n kaksi kaistaa jatkuvat pohjoiseen nelikaistaisen risteysosuuden keskimmäisille kaistoille;
  aiemmin ne jatkuivat vasemmalle kääntyvien kaistalle ja sen viereen, jolloin suoraan ajavat
  mahtuivat vain yhdelle kaistalle). OSM:ssä
  kiihdytyskaista on yleensä mukana kaistamäärässä (2 + 1 → 3), joten liittyvä kaista päättyy
  myöhemmin ja autot vaihtavat siltä kaistaa. Liikennevalot (693 pysäytysviivaa) ovat OSM:n
  `highway=traffic_signals`-solmuista. Suunnallinen valo (`traffic_signals:direction`) koskee vain
  sen suuntaista ajorataa, ja yleensä pimeät valot (hälytysajoneuvojen, raitiovaunujen, siltojen ja
  tasoristeysten) jätetään pois. Suuntaamaton valosolmu tulosuunnan pysäytysviivalla koskisi myös
  risteyksestä poistuvia, joten poistumissuunnan valo (sama solmu vastakkaisen ajoradan valona,
  enintään 25 m valo-ohjatusta risteyksestä) jätetään pois (44 valoa). Pysäytysviiva on 3 m ennen
  valosolmua. Jos se on suojatien jälkeen (suojatie enintään 10 m viivan takana, risteyksen lähellä
  16 m), viiva siirretään 3 m ennen suojatien keskilinjaa (26 valoa), ja risteyksen keskellä olevan
  valosolmun viiva siirretään kohtaan, jossa ajoradan reuna ei vielä levene risteykseen (42 valoa).
  Opastimen tolppa on 0,6 m ajoradan reunan ulkopuolella: reuna on ensimmäinen kantakartan ajoradan
  reunaviiva tai maanpeitteen päällystetyn tien raja oikeanpuoleisimman kaistan reunasta ulospäin
  (683 valolla; muilla reunaa ei löydy 10 m:n päästä). Vasemman puolen nuoliopastin on korokkeella,
  jos vasemmanpuoleisimman kaistan vieressä on muuta kuin tietä (149 valolla). Bussipysäkit (OSM `highway=bus_stop`, 1 830) kytketään
  ajoradalle, jonka oikealla puolella pysäkki on enintään 25 m:n päässä oikeanpuoleisimman kaistan
  reunasta, joten kaksisuuntaisen kadun pysäkki kuuluu vain sen suunnan ajoradalle. Pysäköintialueet
  (OSM `amenity=parking`, ei pysäköintilaitoksia eikä ajoneuvoilta kiellettyjä; 7 952, joista 3 300
  kadun varrella) saavat ruudut (36 302, enintään 16 aluetta kohden): autot rinnakkain riveissä alueen
  reunojen pääsuuntaan, kapealla kadunvarsialueella peräkkäin, eivätkä ruudut ole teillä (myös alueen
  ajoväylät) tai rakennuksissa. Alue kytketään enintään neljään lähimpään kadun ajorataan (ei siltaan
  eikä tunneliin), jonka keskilinja on enintään 40 m:n päässä sen reunasta. Pysäköinti- ja lähtöliike
  (ks. Näkymässä autot eivät katoa) ei saa viedä auton pohjaa (4,8 × 2,1 m) rakennuksen päälle:
  kytkentä jää pois, jos alle puoleen alueen ruuduista pääsee siltä, ja ruutu, johon ei pääse
  jokaiselta jäljelle jääneeltä kytkennältä (pois 2 533 kytkentää ja 10 109 ruutua). Rakennus on
  mukana, jos sen rajaava suorakulmio on alueen lähellä; aiemmin ratkaisi ensimmäinen kärkipiste,
  jolloin esim. Matinkylän Puntaritie 2 puuttui. Espoon liikennemäärä (arkivuorokausiliikenne viimeisimmältä
  laskentavuodelta, WFS `GIS:Autoliikennemaarat`) kytketään 9 175 ajoradalle: lähin samansuuntainen
  osuus enintään 20 m:n päässä kolmen kohdan enemmistöllä; jos osuudelle kytkeytyy ajoratoja
  molempiin suuntiin, kumpikin saa puolet.
- **LAM-pisteet ja tavallinen liikenne:** pääteiden LAM-asemat (34, joista 33:lla on historiaa; mukana
  myös Vihdintie)
  kytketään lähimpään samansuuntaiseen ajorataan (enintään 40 m, suuntaero enintään 45°). Suunta 1
  on tieosoitteen kasvusuunta, jonka ilmansuunta on aseman `bearing`; rampeille numeroitujen teiden
  (tienumero yli 1000) asemat kytketään rampeille. Turunväylän asemien suomenkielinen nimi on
  rajapinnassa tunnus (esim. "Ramppi 21102"), joten nimi johdetaan aseman tunnisteesta
  (`vt1_Espoo_Stensgård` → Tie 1 Espoo Stensgård). Tavallinen liikenne lasketaan kolmen viikon ajoneuvokohtaisesta
  raakadatasta (`/api/tms/v1/history/raw/lamraw_{asema}_{vv}_{päivä}.csv`, noin 4 Mt asemapäivä;
  koottuna välimuistiin `cache/lam_historia`): päivätyypeittäin (ma–to, pe, la, su ja pyhät) vartin
  määrät päivien mediaanina, tuntien keskinopeus sekä paketti-, kuorma- ja rekka-autojen osuudet
  tunneittain (luokka 1 pituuden mukaan, luokat 2 ja 4–5). Raakadatan kellonajat ovat Suomen aikaa.
  Puuttuva asemapäivä (historia vastaa 403) ohitetaan.
- **Ohjaava malli:** puolen minuutin välein (ja pian uusien mittausten jälkeen) jokaisen pisteen
  mittausta verrataan saman päivätyypin ja kellonajan tavalliseen määrään. Liikenne jaetaan koko
  verkolle sovituksella, jossa (1) ajoradan määrä pysyy lähellä tavallista kerrottuna lähimpien
  samaan suuntaan mittaavien pisteiden poikkeamalla (enintään 6 km, painona etäisyys ja suuntien
  yhtenevyys), (2) mitatun ajoradan määrä vastaa mittausta ja (3) jokaiseen liittymään tulee yhtä
  paljon autoja kuin siitä lähtee. Siten tavallista vilkkaampi piste nostaa ympäristönsä
  liikennettä samaan suuntaan, ja peräkkäisten pisteiden ero jakautuu niiden välisille rampeille
  poistumana tai lisäyksenä. Tavalliset määrät koko verkolle lasketaan samalla sovituksella pisteiden
  tavallisista määristä vartin välein. Sovitus on painotettu pienimmän neliösumman tehtävä, jonka
  liittymäehdot ratkaistaan liittogradienttimenetelmällä (noin 1 400 ajorataa, muutama millisekunti).
  Ennakko painotetaan kerran haarautumatonta ketjua kohden, koska OSM pilkkoo tien moneen osaan
  (esim. siltojen kohdalta) ja muuten ennakko painaisi mittausta enemmän. Mittaamattoman ajoradan
  määrä rajataan sen kapasiteettiin (kaistaa kohden 2 100 ajon./h pääväylällä ja 1 900 rampilla);
  mittaus painaa rajaa enemmän. Katuverkkoon liittyvissä solmuissa (rampin pää, tasoliittymä) osa
  autoista poistuu ja osa tulee kaduilta liittymään tulevien ja siitä lähtevien määrien erotuksen
  mukaan.
  Ajoradan keskinopeus on vapaan liikenteen nopeus (rajoitus + 3 %) kerrottuna sujuvuudella:
  lähimpien pisteiden mitattu nopeus suhteessa pisteen vapaan liikenteen nopeuteen painotettuna
  bussien havaintojen kanssa (ks. Bussit nopeusmittareina).
- **Kadut:** kadun ennakko on Espoon liikennemäärä (tai luokan tyypillinen: pää- ja kokoojakatu 4 000,
  muu katu 1 200, asuntokatu 250 ajon./vrk suuntaan) kerrottuna pisteiden keskimääräisellä osuudella
  arkivuorokauden liikenteestä tähän aikaan (viikonlopun pienempi liikenne mukana), ja lähimpien
  pisteiden poikkeama tavallisesta ohjaa sitä suunnasta riippumatta. Liittymäehto koskee vain
  pääväyliä, ramppeja ja pääkatujen keskinäisiä liittymiä: muun kadun liittymässä autoja tulee ja
  lähtee (pihat, pysäköinti), ja asuntokaduilla ja muilla kaduilla pihasta tuleva auto ilmestyy
  ajoradan varrelle. Kadun kapasiteetti on risteysten vuoksi pienempi (pääkatu 900, muu katu 700,
  asuntokatu 500 ajon./h kaistaa kohden), ja kadun nopeus on 95 % rajoituksesta. Raskaan liikenteen
  osuus tulee Espoon liikennemäärästä. Kadun sujuvuuden kertovat bussit (ks. Bussit nopeusmittareina).
- **Bussit nopeusmittareina:** HSL:n HFP-syötteen (`transit.js`) bussit kertovat nopeutensa sekunnin
  välein. Sekunnin välein simuloitavan alueen bussien uudet sijainnit kohdistetaan ajoradalle (suunta
  enintään 25° bussin suunnasta ja sijainti ajoradan kaistoilla; `transit.js` on siirtänyt bussin
  menosuunnan oikealle kaistalle), ja bussin nopeutta verrataan sen vapaaseen nopeuteen (rajoitus,
  enintään 85 km/h, kaarteissa sivukiihtyvyys enintään 1,5 m/s²; vähintään 85 % siitä on vapaata
  liikennettä). Näyte ei kelpaa, jos bussi on pysäkillä tai ovet ovat auki (HFP), se kiihdyttää tai
  jarruttaa yli 0,5 m/s², se on seissyt yli 45 s (tauko päätepysäkillä), ajoradalla on bussikaista
  (bussi ohittaa jonon) tai kohta on pysäkin jarrutus- tai kiihdytysmatkalla (rajoituksesta, esim.
  50 km/h:n kadulla noin 110 m ennen ja 140 m jälkeen), liikennevalojen kohdalla (80 m ennen, 60 m
  jälkeen), kadun liittymässä (25 m) tai liikenneympyrässä. Kelvollinen näyte ohjaa ajoradan ja sen
  suorimpien jatkeiden sujuvuutta kumpaankin suuntaan (pääväylällä 500 m, kadulla 120–200 m,
  painottuen etäisyyden mukaan), ja havaintojen paino vähenee e-kertaisesti viidessä minuutissa.
  Ajoradan sujuvuus on painotettu keskiarvo: kadulla oletus on vapaa liikenne (paino 0,3), pääväylällä
  lähimpien LAM-pisteiden mittaus (paino enintään 2 aseman omalla ajoradalla), ja bussien paino on
  w / (w + 6), kun w on havaintojen määrä noin sekunteina (enintään 20). Hitaasti jonossa ajava bussi
  hidastaa siten ajoradan autot jonon nopeuteen, ja vapaasti ajava bussi kumoaa kaukaisen pisteen
  ruuhkan. Käsittely vie noin 0,1–0,4 ms sekunnissa.
- **Bussit simuloinnissa:** bussi (`transit.js`:n piirtämä kohta, suunta ja nopeus) on simuloinnissa
  este oikeanpuoleisimmalla autokaistalla: mallinnetut autot jonoutuvat pysähtyneen bussin taakse,
  seuraavat hidasta bussia ja ohittavat sen viereiseltä kaistalta. Pysäkillä (HFP:n pysäkki tai ovet
  auki) bussi on pysäkkitaskussa, eikä bussikaistalla ajava ole muiden kaistalla, joten ne eivät
  estä; risteyksen sisäisillä lyhyillä ajoradoilla bussi vain varaa liittymän. Bussin kohdalla
  kaistalla oleva auto siirtyy sen taakse. Valojen edessä (enintään 80 m ennen pysäytysviivaa)
  pysäkin ulkopuolella seisova bussi kertoo, että tulosuunnalla on punainen ja liikenne on
  paikallaan: valo pidetään punaisena (enintään 2 minuuttia), joten bussin edessäkin autot
  pysähtyvät. Uusin HFP-näyte on piirrettyä bussia noin 2 s edellä (piirto on 2,3 s näytteiden
  perässä), joten valot reagoivat ennen piirrettyä bussia: kun uusin näyte liikkuu (yli 1 m/s), valoissa
  seissyt bussi saa vihreän ennen kuin piirretty lähtee, ja pysäytysviiva, jonka bussi on uusimman
  näytteen mukaan jo ylittänyt tai jolle se on matkalla vähintään 4 m/s (enintään 2 s päässä), saa
  vihreän ennen kuin piirretty bussi ehtii sille. Kiertoa siirretään vähiten mahdollisen niin, että
  vihreää on jäljellä vähintään 4 s, ja ristikkäisen suunnan bussin vihreää ei katkaista. Kun bussi
  lähtee, valoryhmän kierto tahdistetaan niin, että tulosuunnan vihreä alkoi bussin lähtöhetkellä
  jonossa edellä olevien lähtöviiveellä (1,2 s jokaista 7 m:ä kohden ja 1 s reaktioaika), ja
  pysäytysviivan ohi punaista vastaan ajava bussi siirtää kiertoa vähiten mahdollisen niin, että valo
  on sille vihreä (nämä enintään 20 s:n välein). Mallin valot ovat siten bussien kulkemissa
  risteyksissä todellisten valojen tahdissa, vaikka vihreän jako on arvio. Testissä (kolme aluetta,
  pysähtyvät ja läpi ajavat bussit, piirto 2,3 s näytteiden perässä) piirretyistä busseista ylitti
  pysäytysviivan vihreällä tai keltaisella aiemmin 79 % ja nyt 98 %, ja valoissa seissyt bussi sai
  vihreän aiemmin 1,0 s piirretyn bussin lähdön jälkeen, nyt 0,6 s ennen (mediaani).
- **Risteykset:** tasoristeyksessä tulijat jaetaan suuntaryhmiin: valoissa pääsuunnittain
  (pohjois–etelä ja itä–länsi), muualla etuajo-oikeutetut (liikenneympyrän kehä, muuten paras
  tieluokka) samaan ryhmään ja muut väistämään; samanarvoisessa risteyksessä ryhmät ovat
  pääsuunnat. Risteykseen ajava varaa sen omalle ryhmälleen ajoajaksi, väistävä odottaa, kunnes
  etuajo-oikeutetun tulijan saapumiseen on vähintään 3,5 s, ja ilman valoja yli 12 s (väistävä 25 s)
  odottanut ryhmä pääsee seuraavaksi (odotus unohdetaan, jos ryhmällä ei enää ole autoa liittymän
  edessä; aiemmin muuta kautta poistunut odottaja saattoi pysäyttää pääsuunnan pysyvästi).
- **Liikennevalot:** saman liittymän valot ovat samassa kierrossa (OSM:ssä tulosuunnilla on usein
  omat valosolmunsa; enintään 60 m toisistaan olevat ovat samaa liittymää, 209 valoryhmää). Tulosuunnat
  jaetaan kahteen pääsuuntaan (vahvimman tulosuunnan kanssa yhden- tai vastakkaissuuntaiset ja muut)
  ja ajosuuntiin. Vihreä jaetaan liikennemäärien mukaan minuutin välein: tulosuunnan mallinnettu määrä
  jaetaan suunnille uloskäyntien määrien suhteessa (kuten autojen reitit) ja kunkin suunnan kaistoille,
  ja vaiheet saavat aikaa kriittisten (kuormitetuimpien) kaistojen kuormituksen suhteessa
  (Webster), vähintään 10 s. Kierron pituus on Websterin mukainen (vaihtoihin kuluva aika ja
  kuormitus suhteessa 1 800 ajon./h kyllästysvirtaan), 60–120 s: hiljaisen ajan pienessä risteyksessä
  vihreää odotetaan vähemmän, ja aamuruuhkan isoissa risteyksissä (Otaniemi 102–120 s) vaihtoihin
  kuluu suhteessa vähemmän aikaa. Vihreän jälkeen on 3 s keltaista ja 1,5 s kaikille punaista.
  Jako muuttuu enintään 5 s ja kierto 10 s päivityksessä, ja uusi jako otetaan käyttöön kierron
  alussa, joten valo ei hyppää. Valoryhmässä, jossa sivusuunnalla ei ole valoja (esim. pelkkä
  suojatie), pääsuunnalla on 90 s:n kierrosta vihreää 65 %. Jakoon kuluu noin 1 ms päivityksessä.
- **Risteysalue:** alue alkaa valon pysäytysviivalta (enintään 40 m ennen liittymää) ja jatkuu alle
  25 m:n ajoratoja pitkin uloskäynnille (erillisten ajoratojen risteyksissä välikaistat). Autot eivät
  jää seisomaan risteysalueelle: pysäytysviivalta ajetaan alueelle vain, kun uloskäynnillä liikenne
  virtaa (ensimmäinen ajaa yli 5 m/s jarruttamatta) tai jonossa on tilaa autolle ja edellä alueella
  oleville, ja kun alueella jo olevat (edellisen vaiheen viimeiset) eivät ole liittymissä samaan
  aikaan. Alueen läpi vasemmalle kääntyvä, joka kohtaa alueen liittymässä vastaantulevat, saa oman
  vaiheensa, jos heitä on vähintään 10 ajon./h kaistaa kohden (vähintään 5 s): pääsuunnan toinen
  ajosuunta kääntyy vaiheen alussa, kun sen oma suoraan ajava liikenne on jo vihreällä ja
  vastaantulevilla punainen, ja toinen lopussa (ns. lead–lag), joten vastakkaiset kääntyjät eivät
  kohtaa toisiaan. Muuten kääntyjä odottaa pysäytysviivalla, kunnes vastaantulevien väli riittää koko
  käännökseen. Saman valoryhmän alueen sisälle osuva valo (OSM:ssä suunnaton valosolmu risteyksen
  jälkeen, 23 kpl) jätetään pois. Aamuruuhkan simuloinnissa risteysalueella seisovia autoja oli
  aiemmin keskimäärin 1–11 (Otaniemi 5,8, Tapiola 10,8, Leppävaara 9,4) ja nyt 0,06–0,6. Yli
  4 minuuttia (kaksi pisintä valokiertoa) seissyt auto poistuu (kääntyy pihaan), joten
  ylikuormitetunkaan risteyksen jono ei jää pysyvästi lukkoon. Otaniemessä Kehä I:n pohjoissuunnan
  läpäisy aamuruuhkassa nousi Laajalahden LAM-pisteellä noin 1 820:sta noin 2 080 ajoneuvoon
  tunnissa (mitattu 2 860); OSM:n mukaan suoraan pohjoiseen jatkaa kaksi kaistaa, ja samaa
  liittymää kuormittavat myös kääntyvät ja sivusuunnat.
- **Kuorma:** verkko ladataan, kun malli on päällä (noin 0,3 s). Sovitus koskee vain liittymäehtoihin
  liittyviä ajoratoja ja jatkaa edellisestä ratkaisusta: mallin päivitys vie noin 20 ms minuutin
  välein ja tavallisen tason laskenta noin 25 ms vartin välein. Tiheällä alueella (Leppävaara,
  Tapiola) simuloitavana on noin 1 500 ajorataa ja aamuruuhkassa 1 000–1 300 autoa: simulointi vie
  ruutua kohden tavallisesti alle 0,5 ms ja enintään noin 1,7 ms.
- **Simulointi** (0,1 s:n askelin; piirrossa auton paikka lasketaan askelten väliin sen nopeudesta ja
  kiihtyvyydestä, joten autot liikkuvat joka piirtokerralla kuten muut ajoneuvot): autot ajavat
  kaistoja pitkin älykkään kuljettajan mallilla
  (IDM: henkilöauto, pakettiauto, kuorma-auto ja rekka omine kiihtyvyyksineen ja aikaväleineen,
  kuorma-autot enintään 83 km/h; henkilöautojen jono purkautuu valoista noin 1,9 s:n välein, eli
  kyllästysvirta on noin 1 900 ajon./h kaistaa kohden). Liittymässä reitti valitaan lähtevien ajoratojen määrien
  suhteessa 1,5 km eteenpäin; reitti ei palaa jo ajetulle ajoradalle eikä käänny 80 m:n matkalla
  vastakkaiseen suuntaan (erillisten ajoratojen risteyksessä kaksi vasenta käännöstä), koska
  liittymän sisäinen kierto lukitsisi liittymän. Kaistaa vaihdetaan reitin ja päättyvän kaistan mukaan (sitä
  pienemmällä välillä, mitä lähempänä kaistan loppu on; vaihtaja hidastaa hieman löytääkseen raon,
  ja ensimmäinen kokonaan takana tuleva jättää tilaa), ohittaakseen ja palatakseen oikealle. Jos
  liittymää varten ei ehdi vaihtaa kaistaa, ajetaan ohi. Samalle kaistalle eri ajoradoilta
  liittyvät vuorottelevat 120 m:n matkalla (vetoketju; valoissa tai liittymässä odottava ja sen takana
  jonottavat eivät ole vuorossa), eikä autoja
  päästetä liittymän tai tulokaistan alun yli toisen päälle. Liittymän sisäiselle lyhyelle ajoradalle
  (alle 25 m) auto ajaa suoraan kaistalle, jolta sen reitti jatkuu, koska siinä ei ehdi vaihtaa
  kaistaa. Rampeilla kaarteet hidastavat (sivukiihtyvyys enintään 2,2 m/s²). Autoja tulee alueelle
  sen reunan ajoradoilta niiden mallinnetun määrän
  mukaan, ja alueelle tuleva ajorata täytetään valmiiksi (tiheys = määrä / nopeus). Simuloitava
  alue on 1,5 km keskipisteestä ja valitaan uudelleen, kun keskipiste siirtyy 250 m.
- **Näkymässä autot eivät katoa:** näkyvällä alueella (1,15 km keskipisteestä) reittinsä päättävä
  henkilö- tai pakettiauto pysäköi reitin varrella (enintään 300 m) olevan pysäköintialueen vapaaseen
  ruutuun, ja muiden reitti jatkuu katuverkkoon poistumatta, kunnes ne ovat alueen ulkopuolella.
  Umpikujan päässä auto kääntyy takaisin vastakkaiselle ajoradalle (kohdassa, jossa käännös ei osu
  rakennuksiin, ks. Tieverkko), ja tunnelissa kääntyvää ei piirretä. Kuorma-auto ja rekka ajavat
  näkyvälle alueelle ulottuvaan umpikujaan vain, jos muuta vaihtoehtoa ei ole (ennemmin äskettäin
  ajetulle ajoradalle), koska niiden käännös ei mahdu kadulle. Reittiä valitessaan auto ei palaa
  kahden minuutin sisällä ajamalleen ajoradalle (korttelin kierto), ei aja kokonaan näkyvän alueen
  sisällä olevaan umpikujaan, ellei sen haarassa ole vapaata pysäköintiruutua, ei käänny piilotetusti
  takaisin (ajorata, jolta pääsee vain vastakkaiseen suuntaan, esim. erillisten ajoratojen välinen
  yhdyskatu) eikä kierrä liikenneympyrää yli kolmea neljännestä, jos muuta vaihtoehtoa on; kääntöpaikan
  silmukkaa ennemmin palataan tulosuuntaan, ja pysäköinnistä umpikujaan päin lähtevä lähtee alueen
  muulle kytketylle ajoradalle. Näkyvää umpikujaa ennemmin jatketaan kuitenkin U-käännökseksi
  tulkitulle ajoradalle (ei suoraan vastakkaiselle): esimerkiksi Leppävaarassa Kehä I:n rampilta
  Kersantinpolun kohdalla suoraan jatkava ramppi tulkittiin U-käännökseksi, koska auto oli ajanut
  80 m:n sisällä Säterinkatua vastakkaiseen suuntaan, ja autot kääntyivät jonossa Kersantinpolun
  26 m:n umpikujassa. Näkyvällä alueella U-käännöksiä oli aiemmin 13–17 minuutissa (näistä 5–12
  jonossa samassa umpikujassa) ja saman ajoradan alle kahdessa minuutissa uudelleen ajaneita 3–13
  minuutissa (Tapiola, Sinikallio, Matinkylä). Reittikorjausten jälkeen U-käännöksiä oli 0,3–5,3
  minuutissa (Leppävaarassa 4,5–4,8) ja tämän jälkeen 0–1,5, joista jonossa 0–0,3, ja
  uudelleenajoja on 0–5,5 (Tapiola, Sinikallio, Matinkylä ja Leppävaara, kaksi ajoa kustakin). Jos
  kaista ei jatku reitille, reitti vaihdetaan suunnalle, johon kaista jatkuu, ja jumiin jäänyt saa
  uuden reitin. Pihoista ja
  katuverkosta näkyvälle alueelle tulevat lähtevät lähimmältä pysäköintialueelta, jolla on autoja
  (enintään 300 m), eivätkä ilmesty tyhjästä. Pysäköintialue täytetään osittain (30–70 %), kun se tulee
  simuloitavalle alueelle. Ruutuun ajetaan ajoradalta käyrää pitkin ruudun eteen ja siitä suoraan,
  ruudusta peruutetaan kääntyen ja ajetaan ajoradalle. Liike ei vie autoa rakennuksen päälle (ks.
  Tieverkko): piirrettyjen autojen pohja leikkasi rakennuksen pohjaa aiemmin 290–690 (Tapiola),
  1 400–1 600 (Leppävaara) ja 4 900–7 800 (Matinkylä) kuvassa kahdessa minuutissa, lähes aina
  pysäköinti- tai lähtöliikkeessä; nyt ei yhdessäkään, paitsi Merituulentien tunnelin suulla
  Tapiolassa, jossa jonottavan auton perä on vielä tunnelissa rakennuksen alla. Tapiolan
  simuloinnissa näkyvällä alueella katosi aiemmin noin 36 autoa ja ilmestyi 31 minuutissa; nyt pysäköi noin 26 ja lähtee pysäköinnistä 31
  minuutissa, ja katoavia on noin 3 (ajoradat, joilla verkko päättyy ilman jatkoa, esim.
  pysäköintilaitokseen). Pysäköidyt autot piirretään 700 m:n päähän.
- **Piirto:** autot ovat yksinkertaisia malleja (henkilö- ja pakettiautot värikkäinä, kuorma-autot
  ja rekat ohjaamon ja perävaunun väreissä; rekan perävaunu kääntyy erikseen; noin 10 %
  henkilöautoista on Tesla Model 3 -malleja: matala viistoperä ilman maskia ja lasikatto Teslan
  tavallisissa väreissä) joukkoliikenteen
  3D-tasolla. Tunnelissa autot eivät näy. Liittymässä auto ajaa kaarta, joka alkaa ennen solmua ja
  päättyy sen jälkeen (kuutiollinen Bézier-käyrä kaistalta kaistalle; suorakulmaisessa käännöksessä
  säde kaduilla 9 m ja pääväylillä 30 m, loivemmassa suurempi, ja kaistojen sivusiirto lisää matkaa,
  koska OSM:n rampit alkavat pääväylän keskilinjalta). Lyhyiden (alle 15 m) ajoratojen, kuten
  erillisten ajoratojen risteyksen välikaistojen, yli kaari jatkuu edelliseltä pitkältä ajoradalta
  seuraavalle, jos se ei poikkea kaistojen kautta kulkevasta ajolinjasta yli 2,5 m (liikenneympyrässä
  kaari oikaisisi keskustan yli). Simuloinnin matkat pysyvät ajoradoilla, ja kaari jaetaan niille
  suhteessa. Yli 14° kääntyvä hidastaa ennen kaarta 3 m/s²:n sivukiihtyvyyden nopeuteen (suorakulmainen
  käännös kadulla noin 19 km/h) ja kiihdyttää kaaren puolivälistä. Kesken oleva kaistanvaihto jatkuu
  uudella ajoradalla, ja hitaasti vaihtava auto kääntyy enintään noin 9°. Aiemmin auto ajoi
  kaistallaan solmuun ja kääntyi auton mitan matkalla, ja sen paikka hyppäsi kaistojen sivusiirron
  verran: neljällä alueella (Tapiola, Otaniemi, Matinkylä, Sinikallio) paikkahyppyjä (yli 0,3 m kuvien
  välillä) oli 900–1 760 ja yli 6°:n suunnanmuutoksia kuvien välillä 850–2 050 minuutissa, nyt 9–36 ja
  7–54. Piirtoon kuluu noin 0,1 ms ja simulointiin enintään 0,1 ms enemmän kuvaa kohden, eikä
  liittymien läpäisy muuttunut (kuuden alueen LAM-pisteillä +1,4 % ja aamuruuhkassa −0,6 %).
  Liikennevalot näkyvät autojen kanssa:
  opastin (tolppa ja kolmen lampun kotelo keltareunaisella taustalevyllä, puolitoistakertaisena)
  on pysäytysviivan kohdalla ajoradan reunan ulkopuolella (jalkakäytävällä, nurmella tai
  korokkeella; reunan puuttuessa 0,8 m kaistan reunasta) ja palava lamppu valon tilan mukaan
  punainen, keltainen tai vihreä. Jos risteysalueen läpi vasemmalle kääntyvillä on oma vaihe,
  nuoliopastin on vasemmalla korokkeella omassa tolpassaan tai, jos koroketta ei ole, oikean opastimen
  tolpassa sen vieressä ajoradan puolella lyhyen varren varassa (aiemmin omassa tolpassaan 1,2 m
  oikean opastimen takana, jolloin opastimet näyttivät kahdelta peräkkäiseltä valolta: alle 4 m:n
  päässä toisistaan seisovia tolppapareja oli 193, nyt 3, ja ne ovat kahden erkanevan ajoradan omia
  OSM-valoja samassa kohdassa). Palavan lampun hehku (12 kuvapistettä) näyttää valon tilan kauempaakin. Ajoradalla seisovia
  tolppia (päällysteellä yli 1,5 m kantakartan reunaviivasta) oli aiemmin 174 pääopastinta 714:stä
  ja 30 nuoliopastinta 245:stä (osa risteyksen keskellä ja 20 mallin kaistalla); nyt niitä on 8
  pääopastinta 671:stä (laajoja päällystettyjä alueita, joilla aineistossa ei ole ajoradan reunaa)
  eikä yhtään nuoliopastinta.
- **Korkeus:** ajoradan korkeusprofiili lasketaan 10 metrin välein kaistojen keskikohdasta
  (kaksisuuntaisella tiellä menosuunnan puolelta) vaihtoehdoista: maastomalli,
  nostetun kannen alla alkuperäinen maanpinta, ajoradan suuntaiset 3D-siltojen kannet ja OSM:n
  sillalla kantakartan kansi (`bridges.js`). Jos ajorata ei ole silta mutta nostettu maastomalli
  (sen alla on tallennettu maa) on vieressä olevan sillan kannen tasolla, maastomalliin on leivottu
  risteävän sillan kansi, ja kohta jätetään pois. Nostamaton maastomalli on maanpinta, vaikka kansi
  olisi samalla tasolla (sillan pää tai OSM:ssä siltana merkitsemätön osuus); aiemmin sekin jätettiin
  pois, ja profiili jäi kellumaan sillan päähän (esim. Piispansillan rampin pää metrin kannen
  yläpuolelle). Profiili sovitetaan vankasti korkeustasoille (dynaaminen ohjelmointi): kaltevuus on enintään
  10 % (korostettuna; todellisuudessa noin 7 %), ja yksittäinen kohta voi vetää profiilia enintään
  3 m, joten esimerkiksi Leppävaarassa Turunväylän leveän eritasoliittymän alla maastomallin
  kansikorkeus ei nosta Kehä I:tä mäelle. Sovituksessa on mukana 300 m edeltäjää ja seuraajaa, jotta
  lyhyen ajoradan korkeus päätetään ympäristön mukaan, mutta ei tunnelin suun yli (tunnelin kohdalla
  maastomalli on sen päällä), ja lopuksi tien pystykaarevuus rajataan.
  Toisiinsa liittyvät ajoradat kohtaavat samalla korkeudella: solmun korkeus valitaan sen ajoratojen
  sovitetuista päistä ja solmun kohdan pinnoista (maastomalli, maa nostetun kannen alla, 3D-sillan tai
  kantakartan kansi). Pää saa tuen ajoradoilta, joiden pää on 0,6 m:n sisällä (paino ajoradan pituus,
  sillalla kaksinkertainen), ja kaikilta, jos se on pinnalla, joten lyhyen tai kelluvan ajoradan pää
  ei siirrä solmua. Jos päät ovat eri tasoilla eikä yksikään ole pinnalla, solmu on maanpinnalla (esim.
  jyrkän kadun mäen harja, jota enintään 10 %:n kaltevuuteen rajattu sovitus ei saavuta), mutta sillan
  kohdalla, jossa taso voi olla kansi tai sen alla oleva maa, päät ratkaisevat: sillan alittavan
  Puolikkotien solmu oli Piispansillan kannella 8 m sovitettuja päitä ylempänä. Tunnelin suulla
  tunnelin pää ei vaikuta solmuun. Aiemmin Kehä I:n ja Kehä II:n tunnelien suulle tulevien ajoratojen
  sovitus nousi kohti tunnelin päällä olevaa maastoa jopa 10 m tien yläpuolelle: tie kohosi suulle
  (Kehä II 9 m, Keilaniemen tunneli 5 m) tai suun solmuun tuli kuoppa (Kehä I Leppävaarassa 9 m). Koko
  Espoon 12 611 solmusta 6 oli yli 3 m kaikkien siihen liittyvien päiden ulkopuolella, nyt 3 (jyrkkien
  katujen harjat, joissa solmu on maastossa), ja 32 solmua muuttui, enimmäkseen tunnelien suilla.
  Ajoradan profiili taipuu päistään solmun korkeuteen enintään 8 %:n rampilla
  (15–120 m), ja kaistan nosto solmussa on enintään solmun muiden ajoratojen nosto. Aiemmin kukin
  ajorata sovitettiin erikseen: Matinkylässä, Leppävaarassa ja Keilaniemessä (799–1 357 liitosta)
  päät erosivat yli metrin 12–25 liitoksessa (selaimessa Piispansillalla jopa 11 m korostettuna), ja
  piirretyn auton korkeus hyppäsi yli 0,5 m 36–86 kertaa minuutissa (suurin 5,3 m, Tapiolantie
  3D-sillan alusta kannelle); nyt eroja ei ole, eikä yli 0,5 m:n hyppyjä (suurin 0,4 m). Sillan
  profiilikohtia yli metrin irti kannesta oli 6–15, nyt Matinkylässä ja Keilaniemessä ei yhtään
  (Leppävaaran Hatsinanpuiston ja Inkerinsillan 10 ennallaan), ja yli 0,2 m maan alla olevia
  profiilikohtia oli 1,1–1,2 %, nyt 0,1–0,2 %, ja piirrettyjä autoja 0,3–0,9 %, nyt 0,05–0,1 %
  (selaimen korkeusmallilla: pelimaaston ruudut, 3D-sillat, korostus 1,5; nostettujen siltojen kohdat
  pois lukien). Risteävän 3D-sillan alla kulkevat tiet pysyvät alla.
  Kumpare, jota kaarevuusraja ei seuraa, jättäisi tien maastomallin alle: enintään 1,5 m
  (korostettuna) alittavat kohdat nostetaan maastomallin tasolle, ja nosto vähenee viereisissä
  kohdissa jyrkästi (suurempi alitus on rakenne, esim. aineistosta puuttuva risteävä silta, jota tie ei
  nouse). Monikaistaisella ajoradalla kaistaa nostetaan enintään 0,8 m, jos maastomalli on kaistan
  kohdalla keskikohtaa korkeammalla (esim. Kehä I:n keskikaiteen tai luiskan reuna, jonka
  korkeusmallin 2,4 m:n ruutu levittää vasemmalle kaistalle noin 0,5 m:n kohoumana). Ladatun
  maastoruudun alueella profiilit ja pysäköityjen autojen korkeudet lasketaan heti uudelleen
  (tarkempi maastomalli latautuu vähitellen, ja zoomaustasolla 16 osa rannan teistä on karkeassa
  mallissa vedenpinnan tasolla), samoin 3D-siltaruudun tai nostetun ruudun alkuperäisen maan
  latautuessa ne ajoradat, joiden laskennasta se puuttui (`bridges.js` ilmoittaa latautuneen
  aineiston), ja lähellä olevien ajoratojen profiilit lisäksi 8 s:n välein. Sillan tai kantakartan
  kansiviivan lähellä olevan ajoradan ensimmäistä profiilia odotetaan, kunnes kohdan siltojen aineisto
  on ladattu (enintään 3 s), joten autot ilmestyvät suoraan kannelle. Näytetty profiili lähestyy uutta
  pehmeästi (aikavakio 0,4 s, enintään 3 m/s), ja uuden ajoradan päät alkavat solmun muiden ajoratojen
  näytetystä korkeudesta, joten liitokset pysyvät yhdessä muutoksenkin aikana. Aiemmin uusi profiili
  vaihtui kerralla, ja kun karkeasta maastomallista tai ilman 3D-siltoja laskettu profiili korjautui
  ylöspäin, auto hyppäsi mukana (selaimessa Piispansillalla 7,9 m latauksen jälkeen). Node-mittauksessa
  (Matinkylä, Leppävaara, Keilaniemi) piirretyn auton korkeus hyppäsi ensimmäisen minuutin aikana yli
  0,5 m enintään 30 kertaa (suurin 10,5 m), kun maastoruudut latautuivat karkeasta tarkkaan 1–15 s:ssa,
  siltojen aineisto latautui vasta 5 s:n jälkeen tai kartta kävi kaukana; nyt ei kertaakaan, paitsi
  20 kuvan sekuntivauhdilla Kehä I:n jyrkässä kohdassa Leppävaarassa (enintään 0,6 m). Auton korkeus
  seuraa profiilia jousena, jonka
  pystykiihtyvyys on rajattu (1,5 m/s² korostettuna) ja jossa tien nousunopeus on mukana, joten
  mäessä auto pysyy tiessä, mutta laskeva profiilin muutos tai ajoratojen liitos ei näy hyppynä (yli
  10 m:n korjaus tehdään heti); tien alle auto jää enintään 0,1 m, eli tien noustessa se nousee heti
  mukana. Pysäköidyn auton korkeus on maanpinta sen kohdalla: keula ja perä nurkkiensa korkeimman
  kohdan tasolla (auto kallistuu rinteen mukaan), eikä keskikohta ole maan alla; aiemmin korkeus
  otettiin kytketyn ajoradan profiilista, ja tietä ylempänä olevalla pysäköintialueella autosta näkyi
  vain katto. Pysäköinnin liikkeessä korkeus vaihtuu ajoradan ja ruudun välillä, eikä auto ole
  maanpinnan alla. Todellisella korkeusmallilla (Tapiola, Otaniemi, Matinkylä ja Leppävaara;
  siltojen kohdat pois lukien) yli 0,2 m maan alla oli aiemmin 4–16 liikkuvaa ja 170–294 pysäköityä
  autoa näkymää kohden (pysäköidyistä 34–161 yli metrin) ja yli 0,5 m maan yläpuolella 66–90
  pysäköityä; nyt maan alla ei ole yhtään, ja yli 0,5 m leijuvia pysäköityjä on enintään 4.

## Lentokoneet

Koneet haetaan neljän sekunnin välein 25 meripeninkulman säteeltä Espoon keskeltä, ja kartalle
otetaan ne, jotka ovat Espoon yllä tai enintään viiden kilometrin päässä sen rajasta. Kone
näytetään ilmoittamassaan korkeudessa (GNSS-korkeus geoidiin korjattuna tai painekorkeus), ja
pystyviiva näyttää kohdan maassa. Hakujen välissä konetta liikutetaan nopeuden, suunnan ja
nousunopeuden mukaan, ja uuden sijainnin tuoma korjaus häivytetään pehmeästi. Kaukaa katsottaessa
koneet näytetään suurennettuina. Reitit tulevat lentotunnuksen perusteella tietokannasta, joka
voi olla vanhentunut; jos matalalla lentävän koneen reitissä ei ole Helsinki-Vantaata, reitti
merkitään epävarmaksi.

## Laivat ja veneet

Alusten AIS-sijainnit haetaan Digitrafficista kymmenen sekunnin välein 25 km:n säteeltä, ja
kartalle otetaan alukset, jotka ovat Espoon vesillä tai enintään kahden kilometrin päässä rajasta.
Yli 30 minuuttia vanhat sijainnit jätetään pois, samoin paikallaan olevat lähettimet, joiden
kohdalla maasto on korkeusmallin mukaan yli viisi metriä merenpinnan yläpuolella (esim.
laitevalmistajien testilaitteet). Hakujen välissä alusta liikutetaan nopeuden ja kurssin mukaan.

Alustyypin mukaan malli on rahtialus, säiliöalus, matkustaja-alus, työvene (myös hinaajat,
luotsi- ja pelastusveneet), purjevene tai moottorivene. Nimi, tyyppi, määränpää ja mitat haetaan
kerran alusta kohden. AIS kertoo GPS-antennin etäisyyden keulaan, perään ja kumpaankin kylkeen,
joten malli skaalataan aluksen todelliseen pituuteen ja leveyteen ja sijoitetaan oikein antennin
suhteen.

## Sähköautot latauksessa

Latauspisteiden tila tulee Fintrafficin AFIR-rajapinnasta (Digitraffic), joka kokoaa
latausoperaattorien tiedot ja päivittää koosteen minuutin välein. Selain hakee koosteen minuutin
välein, ja jokainen latauksessa (CHARGING) oleva latauspiste näytetään henkilöautona latauspaikan
vieressä. Lähikuvassa auton yllä välkkyy salama, ja kaukaa autot näkyvät keltaisina pisteinä.
Salama piirretään 3D-tasolla, joten rakennukset ja maasto peittävät sen, ja se näkyy vain
enintään 1,5 km:n päässä näkymän keskipisteestä (lähikuvassa lähialueen säteellä).
Klikkaamalla näkee latauspaikan, operaattorin, liittimen ja tehon, latauksen alkamisajan sekä
paikan muiden pisteiden tilanteen. Espoossa ja Kauniaisissa on 139 latauspaikkaa ja noin 1 200
latauspistettä.

Operaattori kertoo vain latauspisteen tilan, ei auton paikkaa, joten autot sijoitetaan
latauspaikan ympärille rinnakkain. `build_data.py lataus` laskee jokaiselle latauspaikalle
valmiiksi pysäköintiruudut (`public/data/lataus.json`):

- Operaattorin ilmoittama sijainti on joskus kaupan tai osoitteen kohdalla, jopa yli 100 metrin
  päässä latauspisteistä (esim. K-Market Maarinsolmu 125 m). Siksi latauspaikan sijainniksi
  otetaan OpenStreetMapiin kartoitettu latausasema, jos se vastaa latauspaikkaa: enintään 300
  metrin päässä ja kaksi perustetta täsmää (nimi, merkki tai operaattori, latauspisteiden määrä),
  tai yksi peruste 100 metriin asti. Eri merkin asema hylätään. Vastaava asema löytyy 46
  latauspaikalle, ja 34 sijaintia siirtyy yli 10 metriä (14 yli 50 metriä). Jos asema on
  kartoitettu alueena, autot sijoitetaan ensisijaisesti sen sisään.
- Ruudut sijoitetaan muuten ensisijaisesti OpenStreetMapin pysäköintiruutuihin, sitten pysäköintialueille
  riveihin latauspaikkaa lähimmän reunan viereen (autot 2,7 metrin välein, keula reunaa kohti) ja
  vasta viimeiseksi latauspaikan kohdalle lähimmän tien suuntaisesti.
- Auto ei saa olla tiellä eikä kevyen liikenteen väylällä: sen etäisyys väylän keskiviivaan on
  vähintään puolet väylän leveydestä (tyypin, kaistamäärän tai leveystiedon mukaan) ja marginaali.
  Se ei myöskään saa olla rakennuksen sisällä (kartan 3D-rakennukset) eikä toisen auton päällä.
- Pysäköintitalon latauspaikan autot sijoitetaan talon sisäänkäynnin luo.
- Ruudut jaetaan vierekkäisten latauspaikkojen kesken vuorotellen, joten kumpikin saa lähimmät
  ruutunsa.

Selaimessa uusi lataus saa latauspaikan ensimmäisen vapaan ruudun, joten autot ovat rinnakkain
latauspaikan vieressä, ja auto pysyy ruudussaan koko latauksen ajan.

## Maamerkit

Kaksi vesitornia piirretään omina malleinaan (`public/landmarks.js`), ja niiden rakennukset
piilotetaan 3D-rakennuksista:

- Haukilahden vesitorni: rakennusaineistossa pelkkä 45 metrin varsi, koska pohjana on vain varren
  pinta-ala. Mallissa keskivarsi ja kuusi pilaria, kalottimainen "lentävä lautanen" (halkaisija
  45 m), ravintolakerros ja kupoli. Lautasen paksuutta ei ole julkaistu, joten se on arvio.
- Otaniemen vesitorni (Alvar Aalto, 1970–72): rakennusaineistossa 46 metriä korkea umpinainen
  12-kulmio. Mallissa vapaamuotoinen alaosa, 12-kulmainen kartiopohjainen säiliö 12 pylvään
  varassa (halkaisija noin 35 m ja yläreuna 44 m LOD2-mallista), säteittäiset palkit,
  kierreportaan lieriö, viuhkamainen kattokerros, antennimittaustorni (huippu 52 m) ja piippu.
  Piipun paikka ja alaosan muoto on arvioitu valokuvista.

Neljä tunnettua rakennusta piirretään kokonaan Espoon 3D-kaupunkimallin (LOD2) pinnoista:
Dipoli (Raili ja Reima Pietilä, 1966; 661 pintaa), Suomen luontokeskus Haltia (Lahdelma &
Mahlamäki, 2013), Keilaniemen torni eli Accountor Tower (1976) ja Tapiolan kirkko (Aarno
Ruusuvuori, 1965). `build_data.py maamerkit` poimii rakennukset välimuistissa olevasta
3D-mallista (`LANDMARK_BUILDINGS`) tiedostoiksi `public/data/maamerkit/<id>.json`. Mallit
väritetään kuten muut rakennukset (luokka, vuosi tai korkeus, katot hieman tummempina, tai
luonnolliset värit), ne
noudattavat 3D-rakennusten valintaa, ja klikkaus avaa rakennuksen
tiedot kuten muissakin rakennuksissa, lisänä maamerkin omat tiedot. Espoon 3D-mallissa on
myös valokuvatekstuurit, mutta niillä rakennukset erottuivat liikaa muista. Lisää maamerkkejä
saa lisäämällä rakennustunnukset `LANDMARK_BUILDINGS`-luetteloon ja määrittelyn `layers.js`:n
`LANDMARKS`-luetteloon.

## Rakennuksen tiedot

Rakennusta klikkaamalla näkyvät rakennusaineiston tiedot (korkeus, kerrokset, valmistumisvuosi,
käyttötarkoitus, osoite, asunnot, kantava rakenne, rakennustunnus ja kaltevakattoisilla
räystään korkeus). Lisäksi Espoon rakennusrekisteristä (avoin WFS `GIS:Rakennukset`) haetaan
rakennustunnuksella kerrosala, kokonaisala, tilavuus, kellarin pinta-ala, huoneistojen määrä,
lämmitystapa, lämmön lähde, käyttötilanne, valmistumispäivä, kiinteistötunnus ja vanhan muodon
rakennustunnus. Haku tehdään vasta klikattaessa (yleensä alle sekunti, kylmänä muutama sekunti),
ja vastaukset muistetaan. Rakennusluvat (`GIS:Rakennusluvat`, `GIS:RakennusluvatEspoo`),
rakennusvalvonnan aineistot (`rakval:*`) ja kattoviivat (`GIS:RakennustenKatot`) vaativat tunnukset.

## Sillat

Maanmittauslaitoksen korkeusmallista sillat on poistettu, joten tie notkahti sillan
kohdalla alla olevan tien tai joen tasolle, ja ajoneuvot sukelsivat mukana. Siltojen päistä on
usein poistettu myös penkereen pää, jolloin tiehen tuli kuoppa juuri ennen siltaa. Siksi
korkeusmalli nostetaan siltojen kohdalla kannen tasolle. Nosto lasketaan valmiiksi
(`build_data.py`): skripti hakee Mapterhornin korkeusmallin tiilet (zoom 13–15) siltojen kohdalta,
nostaa kannet ja tallentaa muuttuneet tiilet häviöttömänä WebP:nä kansioon `public/tiles/korkeus`
(519 tiiltä, noin 35 Mt). Selain hakee siltojen kohdalla nämä tiilet ja muualla alkuperäiset
(`sillat.json` kertoo, mitkä tiilet on nostettu), eikä se käsittele korkeusmallia itse. Nosto tekee
sillasta umpinaisen: sillan alta kulkeva tie tai joki jää nostetun maaston alle.

Kannen korkeus tulee Espoon kantakartan mitatuista viivoista:

- Siltojen reunaviivat (`kanta:Silta`): kannen reunoiksi tulkitaan samansuuntaiset, samalla
  korkeudella olevat viivat 3–40 metrin päässä toisistaan.
- Siltaviivoista puuttuu usein toinen reuna; esimerkiksi Otasolmun kiertoliittymästä (Kehä I kulkee
  sen alta) on vain sisäkaaret. Siksi siltojen lähellä (40 m) haetaan myös ajoväylien ja kevyen
  liikenteen väylien reunaviivat (`kanta:Liikennevayla`, `kanta:Kevyenliikenteenvayla`). Kunkin
  reunaviivan vierestä etsitään lähin samansuuntainen viiva kummaltakin puolelta: jos se on samalla
  korkeudella (enintään kahden metrin ero, sillä siltaviiva on usein reunapalkin päällä ajorataa
  ylempänä), väli on kantta ja siitä tulee kaistale. Alla kulkevan tien reuna on metrejä alempana,
  joten kaistale ei peitä sitä. Kaistaleen kohdalla on oltava samansuuntainen OpenStreetMapin tie
  tai raide (esim. Raide-Jokerin kaareva silta Kehä I:n yli Laajalahdessa), jottei kahden tien
  välistä luiskaa tai rinnakkaisten siltojen väliä täytetä (siltaviivan ja ajoradan reunan välinen
  enintään 8 metrin kaista kelpaa ilmankin), ja siltaviiva samalla korkeudella enintään 30 metrin
  päässä: mukaan tulevat siltojen päät mutta eivät sillan alittavat tiet.
- Raiteiden keskilinjat (`kanta:Raide`, koko Espoo): raiteelle tehdään kaistale, joka on raiteen
  kohdalla (1,6 m keskilinjasta) mitatulla korkeudella (mediaani 10 metrin matkalta); sen
  ulkopuolella maasto laskee penkereen luiskana (1:3) maanpintaan enintään 7 metrin päässä. Luiska
  vain täyttää enintään 4,5 metrin kuoppia eikä peitä siltojen kansia. Korkeusmalli on paikoin
  ajalta ennen raidetta (esim. Raide-Jokeri Laajalahdessa on 1,5–2 metriä vanhaa maanpintaa
  ylempänä), jolloin raiteelle tulee loiva penger.

Kansista ja kaistaleista tehdään korkeusmallin pikseleittäin yksi pinta. Kansi tai kaistale nostaa
pikseliä vain, jos maanpinta on sen alapuolella (kaistale vähintään 0,5 metriä, koska kaistaleita
on myös tasaisella maalla tien kohdalla). Päällekkäiset kannet ja kaistaleet kuvaavat samaa
ajorataa (alempi on ajoradan tai raiteen pinta, ylempi esim. siltaviivan reunapalkki), joten pinta
on alin niistä. Yli 3 metriä ylempänä oleva pinta on oma tasonsa (silta toisen yllä), ja silloin
pinnaksi tulee ylempi taso, kuten ylhäältä katsottuna näkyisi. Kaistaleiden pikselit siistitään avauksella
(3 × 3): tukimuurin tai luiskan yläreunalle osuvat 1–2 pikselin kaistat jäävät pois, jottei niistä
tule piikkejä, mutta kansi säilyy.

**Korkeusmallia uudemmat tiet.** Korkeusmalli on paikoin vanhempi kuin tie. Esimerkiksi Kehä I:tä
on parannettu Laajalahden kohdalla (liittymiä on korvattu silloilla ja eritasoliittymillä), ja
Turuntien liittymän kohdalla tie kulkee nyt 2–6 metriä korkeusmallin maanpintaa alempana. Tien
pinta aaltoili vanhan maanpinnan mukaan. `build_data.py` vertaa kantakartan ajoväylien reunojen
mitattua korkeutta korkeusmalliin 20 metrin ruuduittain; siltojen ja tunnelien läheltä (20 m) ei
verrata, koska silta puuttuu korkeusmallista ja tunnelin päällä on maata. Jos reunat ovat ruudussa
mediaanina vähintään metrin korkeusmallia alempana yhtenäisellä, vähintään kolmen ruudun alueella,
tie on rakennettu tai laskettu keilauksen jälkeen. Tällaisia alueita löytyi 21, enimmäkseen uusilla
asuinalueilla ja työmailla (esim. Kiviruukki, Hehkurinne). Alueella (+40 m) tienpinta lasketaan
samalla korkeudella olevien reunaviivojen välisistä kaistaleista (sivukaltevuus enintään metri),
mitatut reunapisteet pidetään omalla korkeudellaan, ja kaistaleiden väliin jääviin aukkoihin
(esim. rampin erkanemiskohta) levitetään mitattu pinta OpenStreetMapin tiealueella (leveys tien
tyypin ja kaistojen mukaan). Tien ulkopuolella maasto liittyy uuteen pintaan luiskana (1:1,5,
enintään 15 m). Yli 3 metriä ylempänä oleva tienpinta on oma tasonsa, esimerkiksi uusi silta, jota
ei vielä ole siltaviivoissa, ja se jää pinnalle. Kannet nostetaan korjatun
maanpinnan yläpuolelle, mutta korjatulla tienpinnalla ajoväylien kaistaleita ei nosteta. Korjattujen
tiilten mitatuista reunapisteistä, joiden korkeus muuttui, 93 % on nyt 0,3 metrin päässä mitatusta
(ennen 6 %).

Tarkimmista tiilistä (zoom 15) tallennetaan myös nostettujen pikselien (korjattu) maanpinta
(`public/tiles/korkeus/maa`, muualla musta). Selain lataa sen, kun se hakee nostetun tiilen. Sillan
ali kulkeva ajoneuvo (`public/transit.js`) lähestyi alempaa ja pysyy alla olevan tien tasolla, ja
uoma (`public/streams.js`) kulkee sillan alla maanpinnalla. Sillalle kannen korkeudelta,
esimerkiksi penkereeltä, tullut ajoneuvo pysyy kannella. Pelillisen maaston 3D-silloilla kannelle
pääsy ratkaistaan ajosuunnasta (ks. Pelillinen maasto).

## Purot ja joet

Uomat ovat OpenStreetMapista: joet, purot ja kanavat Espoossa ja enintään 500 metrin päässä
rajasta (585 km, josta rumpuja 28 km). OSM:n viivat on piirretty virtaussuuntaan. Espoossa ne
kulkevat Syken uomaverkoston kanssa samaan suuntaan 99,9 %:ssa niistä uomista, jotka ovat
molemmissa. Selain tasoittaa uomat Chaikinin kulmanleikkauksella kahdesti, jotta mutkat ovat
pyöreitä. Yhtymäkohdat ja muut osuuksien rajat pysyvät paikallaan. Uomat piirretään maaston
pintaan, viivan leveys kasvaa valuma-alan mukaan, ja rummussa viiva on haalea. Aineisto on
tiedostossa `public/data/purot.json` (`build_data.py purot`).

OSM:n uoma on paikoin piirretty mutkia oikaisten tai 20–30 metriä sivuun (esim. Lepsämänjoki
Espoon pohjoisrajalla), vaikka kartan vesialueet (HSY:n maanpeite 2024) osuvat uomaan: se näkyy
Maanmittauslaitoksen korkeusmallin rinnevarjosteessa, ja Syken uomaverkosto kulkee samassa
kohdassa. Kun OSM:n viiva lähtee vesialueelta ja palaa sinne (enintään kilometrin pätkä, enintään
100 metrin päässä vesialueesta), pätkä korvataan vesialueen keskilinjalla: metrin ruudukossa
haetaan lyhin reitti, jossa askel on sitä halvempi, mitä kauempana rannoista se on. Korjaus
alkaa ja päättyy vesialueen sisältä. Järviä, rumpuja ja pätkiä, joiden uusi reitti olisi kaukana
OSM:n viivasta tai eripituinen, ei muuteta, joten vesialueen vieressä kulkeva oja ei siirry
lampeen. Pätkän sisään jääneet yhtymäkohdat siirtyvät uudelle viivalle, ja sivu-uomat jatkuvat
niihin. Korjattuja pätkiä on 120 (11 km).

Kunkin uoman yläpuolinen valuma-ala lasketaan Syken valuma-aluejaon pienimmistä alueista. Alueen
oma pinta-ala jaetaan sen uomille pituuksien suhteessa, ja se kertyy alavirtaan. Järvien kohdalla
OSM:n uomat katkeavat, joten alueiden purkupisteissä kertymä korjataan Syken laskemaan
yläpuoliseen valuma-alaan. Kun uoma haarautuu (esim. myllykanava), vesi jatkaa päähaaraan.

Virtaamaa mitataan Espoossa vain Espoonjoesta. Syken asemalta tulee päiväarvo noin vuorokauden
viiveellä, ja aseman valuma-ala on 126 km². Selain hakee uusimman arvon tunnin välein Syken
hydrologiarajapinnasta. Muiden uomien virtaama arvioidaan olettaen, että neliökilometriltä valuu
yhtä paljon vettä kuin Espoonjoen valuma-alueelta: Q = Q_asema · A / A_asema. Kaupunkipurot
reagoivat sateeseen nopeammin, joten arvio on suuntaa-antava. Selite vertaa Espoonjoen
virtaamaa saman kuukauden mediaaniin (päiväarvot vuodesta 1995).

Lähikuvassa (zoom 13,5 tai lähempää) uoman päällä on nauha, jossa alavirtaan kulkee valkoisia
valopulsseja (`public/streams.js`, joukkoliikenteen 3D-tasolla). Nauha seuraa tasoitettua uomaa,
joten pulssit kaartuvat mutkissa uoman mukana. Aiemmin suorat virtaviivat oikaisivat mutkat
sahalaitaisiksi. Nauhan geometria on kiinteä, ja pulssit lasketaan varjostimessa matkasta uomaa
pitkin ja ajasta. Liike on nopeutettu, ja se on mitoitettu näytön pikseleissä: mitä suurempi
virtaama, sitä nopeampia ja leveämpiä pulssit ovat. Isossa uomassa pulssin keskikohta kulkee
reunoja edellä kuten virtaus. Sillan kohdalla nauha kulkee kannen alta alkuperäisellä
maanpinnalla, eikä rummuissa näytetä pulsseja.

## Pelillinen maasto

Maaston pinta piirretään pelillisenä: koko Espoo tarkkana (maanpeite tekstuureina, tiet viivoineen,
3D-sillat ja metsissä 3D-puut). Pohjana on HSY:n maanpeiteaineisto 2024: vesi, pellot, matala kasvillisuus, paljas
maa, avokalliot, puusto neljässä korkeusluokassa (2–10, 10–15, 15–20 ja yli 20 m), muut päällystetyt
pinnat, päällystämättömät ja päällystetyt tiet sekä rakennukset. `build_data.py` hakee luokat
HSY:n karttapalvelusta yhtenä kuvana ruutua kohden ja tunnistaa luokan tyylin täyttöväristä
(selite JSON-muodossa). Ne tallentuvat harmaasävyruutuina (arvo = luokka) häviöttöminä WebP-kuvina
(noin 30 % pienempiä kuin PNG) kansioon `public/tiles/maanpeite` (taso 16, 1024 px eli noin 0,3 m).
Tarvittavat ruudut valitaan yleiskuvasta (alla): maata sisältävät haetaan (4 039), pelkkää merta
olevat ja muut yhden luokan ruudut ovat vain luettelossa `public/data/maanpeite.json` (`tasaiset`,
6 407), ja Espoon ulkopuolella käytetään yleiskuvaa. Kuvia on 4 025 (141 Mt). Kaukaisempia
ruutuja varten tarkoista kootaan ruudun yleisimmällä luokalla välitaso 14 (1024 px eli noin 1,2 m;
416 kuvaa, 25 Mt), jolloin kaukaisen ruudun maalaukseen riittää yksi luokkaruutu kuudentoista sijaan.
Espoon rajana on HSY:n seutukartan kuntaraja vesialueineen; rajan ulkopuolelta säilytetään vain meri
(HSY:n merialue-taso haetaan rajan ruuduille erikseen), joten naapurikuntien maa ja järvet jäävät
tyhjiksi. Kauniainen jää pois kuten muutkin naapurikunnat. Tilastokeskuksen 1:1 000 000 -raja
(`espoo_raja.geojson`) seuraa rantaa niin karkeasti, että esim. Keilaniemi jäisi sen ulkopuolelle.

Loitonnettua näkymää varten koko Espoosta on yleiskuva (`build_landcover_overview`): taso 12
(1024 px eli noin 4,8 m) haetaan HSY:ltä ja taso 9 (noin 38 m) kootaan siitä ruudun yleisimmällä
luokalla, sillä HSY:n palvelin ei ehdi piirtää niin laajaa kuvaa. Tiheät ruudut eivät ehdi
palvelimen aikarajaan kokonaisina, joten ne haetaan neljänä palana. Karkeassa kuvassa pienimmät
kuviot jäävät piirtymättä, ja raot täytetään viereisellä luokalla. Espoon rajan ulkopuolelta mukana
on vain meri, jonka HSY:n merialue-taso antaa nopeasti yksinään, jottei rannikko katkea rajaan;
tasolla 9 meri on koko ruudun alueelta. Naapurikuntien maa jää tyhjäksi (59 + 4 ruutua, 3,6 Mt).

Selain maalaa luokista tekstuurit työsäikeessä (`public/pelimaasto_worker.js`): metsissä on
latvuksia (korkeammassa puustossa suurempia ja tummempia), pelloilla vakoja, vedessä aaltoja, kalliossa
halkeamia, pihoilla laatoitus ja teillä asfaltti tai sora. Kuviot lasketaan maailman
koordinaateista, joten ne jatkuvat ruudusta toiseen, ja luokkarajat ovat hieman epäsäännöllisiä ja
lähikuvassa tummalla ääriviivalla. MapLibre levittää ruudut maaston päälle rasteriruutuina
(tasot 8–19, joten tekstuuri pysyy terävänä lähelläkin), ja rinnevarjostus antaa maastolle muodot.
Lähellä (karttaruudun taso 16 ja tarkemmat) luokat tulevat tarkoista ruuduista, kauempana (14–15)
välitasosta, jonka pikseli on enintään maalattavan pikselin kokoinen, ja loitonnettaessa ja Espoon
ulkopuolella yleiskuvasta, jolloin luokkarajojen epäsäännöllisyys kasvaa yleiskuvan karkeuden
mukaan. Kauempaa katsottaessa (pikseli yli 3 m) luokat
väritetään tekstuurin keskivärillä, sillä hienot kuviot sekoittuisivat kohinaksi.
Ruudun maalaus vie työsäikeessä 13–50 ms.

Maaston päällä ovat kantakartan ajoratojen, kevyen liikenteen väylien ja polkujen reunaviivat
(myös ajoradan merkinnät, kuten nuolet) sekä kadunnimet kantakartan sijainnein ja suunnin
(vektoritiilet, ks. Laatat ja lataus). Nimet ovat maaston
pinnassa kuten kantakartassa, ja suunta (kantakartassa suuntakulma pohjoisesta) käännetään
luettavaksi. Espoon ulkopuoli on maaston keskisävyä
(rinnevarjostus on koko näkymässä). 3D-maastotilassa MapLibre (4.7) näyttää puuttuvan
rasteriruudun tilalla vain neljä alaruutua tai ladatun yläruudun ja piilottaa muut, joten
loitonnettaessa maastoruutu jäi toisinaan yhdeksi kuvaksi ilman pintaa ja kartta välähti.
Pelillisen maaston pinnalle ja varjostukselle pidetään siksi puuttuvan ruudun ladatut ylä- ja
alaruudut näkyvissä myös MapLibren välimuistista (`keepLoadedTiles`), ja taustan sävy on sama kuin
maaston, jottei harvinainen jäljelle jäävä aukko erotu. Sama säilytys on viivojen vektoritiilillä,
sillä ne tulevat verkosta.

Lisäksi OpenStreetMapista ovat kaistaviivat, suojatiet ja raiteet. Pääteille (moottori-, valta-,
kanta-, seutu- ja yhdystiet) tehdään kaistamäärän (`lanes`, oletuksena yksi kumpaankin suuntaan)
mukaan kaksisuuntaisille keskiviiva ja saman suunnan kaistojen väliin kaistaviivat, kaikki
valkoisia (kaista 3,25–3,75 m, 3 m viiva ja 9 m väli); asuntokaduilla ei ole viivoja. Viivat
katkaistaan risteysalueilla: risteys on solmu, johon yhtyy vähintään kolme ajotien osaa, ja viivat
jätetään pois leveimmän risteävän tien puolikkaan ja 3 metrin säteeltä. Suojatiet ovat ylitysväyliä
(`footway=crossing`) tai ylityskohtia (`highway=crossing`), joille väylää ei ole, jolloin ylitys
tehdään ajoradan poikki; merkitsemättömät jätetään pois. Ylitysväylä rajataan ajoradan leveydelle
(kaistamäärästä, `carriageway_half`, vinossa ylityksessä pidemmälle) niistä kohdista, joissa se ylittää
ajotien keskilinjan: OSM:ssä ylitysväylä jatkuu usein jalkakäytävälle asti, ja joskus koko pyörätie on
merkitty ylitykseksi (pisimmillään 280 m), jolloin pyörätien jatke näkyi pitkänä katkoviivana tien
vieressä. Rajattuna ylitys on mediaaniltaan 6 m ja enintään 14 m. Ne piirretään seepraksi
(3 m leveä, 0,5 m raidat ajoradan suuntaisina), ja pyörätien jatkeet kahtena rivinä 0,5 m neliöitä. Raiteet (juna ja
raitiovaunu, ei tunneleissa) piirretään sepelipohjana, ratapölkkyinä ja kahtena kiskona noin
1,5 metrin päässä toisistaan. Leveydet ovat metreinä, joten ne skaalautuvat zoomauksen mukana.
Metro on tunnelissa, joten sen raiteita ei piirretä. OpenStreetMapin väylät haetaan Overpassista
12 palana (koko Espoo yhtenä kyselynä ei ehdi palvelinten aikarajaan). Kantakartan WFS vastaa
ruuhkassa toisinaan tyhjällä kohdejoukolla (HTTP 200), joten tyhjä vastaus haetaan vielä kahdesti
väliaikaiseen tiedostoon (epäonnistunut haku ei vie edellistä), ja kolmesti tyhjä ruutu merkitään
(`.tyhja`), jottei sitä tarkisteta joka ajossa uudelleen. Mukaan otetaan Espoon
väylät (HSY:n kuntaraja vesialueineen, 60 m:n vara), joten esim. lahden ylittävä silta on mukana mutta
naapurikunnan (myös Kauniaisten) silta ei.

Sillat ovat pelillisessä maastossa 3D-malleja (`public/pelimaasto.js`): kansi (1 m paksu,
pinnassa asfaltti, kevyen liikenteen sillalla vaalea ja raidesillalla sepeli), reunoilla 0,9 m
kaiteet ja 24 metrin välein pilarit. Pääteiden silloilla kannen pinnassa jatkuvat tien kaista- ja
keskiviivat samoilla siirroilla kuin maassa (sama laskenta, `lane_offsets`). Ajotiesilloilla
ajoradan reunaviivat jatkavat maanpinnan reunaviivoja: niiden sivusijainti otetaan kantakartan
reunaviivoista enintään 8 m sillan päiden ulkopuolelta, ja jos se on päissä eri, se vaihtuu
tasaisesti (ilman niitä reuna on metrin päässä kannen reunasta). Reunaviivoiksi kelpaavat vain sillan
suuntaiset (enintään 25°) viivat kannen pään korkeudelta (±1,5 m, `EDGE_DZ`), ja jos niitä on enemmän
kuin kaksi, uloimmat; muuten kannelle tuli jopa 12 viivaa esim. sillan alta poikittain kulkevan tien
reunoista. Ne tehdään OpenStreetMapin siltaosuuksista
(663 siltaa jatkeineen, ks. Laatat ja lataus); kannen leveys tulee kaistamäärästä
(+ 1 m reunoille) ja korkeus siltojen kohdalla nostetusta korkeusmallista (kantakartan mitatut
kannet) tai, jos se on alempana, suoraan sillan päiden välillä; päiden korkeus on tien pinnasta
4 m sillan ulkopuolelta (esim. Kehä I:n alikulun kohdalla kantakartan kansi on mitattu 1–1,7 m
ajorataa alempaa). Jos sillan pää jatkuu toisena siltaosuutena (yhteinen OSM-solmu, esim. liittymä
sillalla), pää on viereisen osuuden kannen korkeudella; muuten lyhyt osuus kallistui maahan ja kansi
loppui ilmaan. Kaiteita ei piirretä sellaisen janan sivulle, jonka jokin kohta (2 m välein) on toisen
sillan kannella (`ka`: kaiteet janoittain), jottei liittymän keskelle jää kaiteita. Vapaaseen päähän,
joka on yli metrin maaston yläpuolella (esim. portaisiin tai rakennukseen päättyvä kevyen liikenteen
silta), tulee päätuki (`tu`; 35 päätä), jottei kansi jää ilmaan. OSM:n silta päättyi paikoin ennen
avattua kantaa, jolloin sillan pään ja kannen tasolla jatkuvan maan väliin jäi rako, johon bussi
putosi. Vapaata päätä jatketaan siksi suoraan avatun raon yli, kunnes pelillinen maasto on enintään
0,5 m kannen pään alapuolella (`bridge_gap`, enintään 15 m, ja vain jos rako on avattua kantaa eikä
esim. portaat): 68 päätä, yhteensä 280 m. Ajoteiden siltojen yli 3 m:n raot vähenivät 12:sta 2:een.
Pelillisessä tilassa korkeusmallin tiilet vaihdetaan siltojen kohdalla versioon, jossa
OSM:n siltojen kohdalla kaikki nostot ovat auki ja niiden ympäriltä on poistettu noin 3,5 metrin
täyttö (`public/tiles/korkeus/peli`, `build_data.py`; 316 tiiltä, 21 Mt). OSM:n silta on usein
kantakartan kantta lyhyempi tai kapeampi: esim. Turvesuontien silta Kehä I:n yllä Laajalahdessa
jatkuu rampin yli, ja avaamatta jäänyt kansi näkyi 3D-sillan jatkona maaston kohoumana, jonka kyljet
olivat pystysuoria seiniä sillan alla. Siksi auki ovat myös kannet, kaistaleet ja raiteet, jotka ovat
OSM:n sillan kohdalla (`mark_bridge_pieces`), kaikkialla, missä ne ovat vähintään 2 m maanpinnan
yläpuolella (`OPEN_MIN`), ja OSM:n siltaa jatketaan sen päästä lähteviä teitä pitkin avatun kannen
matkalle (`bridge_extensions`, enintään 60 m; 45 jatketta, yhteensä 457 m). Kantta ei kuitenkaan avata muiden teiden
ja raiteiden kohdalta siltä matkalta, jolla niiden kantakartan ajoradan reunaviivat on mitattu kannen
korkeudelle (`road_footprints`): tie kulkee silloin kannella, vaikka OSM:n silta ei jatku sen
kohdalle (esim. sivusta sillalle liittyvä tie), ja muuten se katkeaisi aukkoon. Sillan ali kulkevien
teiden, myös sillan päästä alas laskeutuvien ramppien, reunaviivat ovat alempana. Avatun kannen kohdalle
jää näin vain 46 m ajotietä ilman 3D-siltaa (koko Espoo, 2 m välein; ennen suojaa 160 m), ja yli
3 m:n porraskohtia pelillisessä korkeusmallissa on 6 961 (ennen 10 834). Jatkeet tallennetaan tiedostoon `sillat.json`
(`jatkeet`), ja pelillisen maaston viivat ja 3D-sillat tehdään väylistä, joissa jatke on erotettu
tiestä omaksi siltaosuudekseen (`game_ways`). Korkeusmallista on poistettu sillat ja niiden alue
täytetty alemmasta maasta, joten kannen pään ulkopuolelle jäi paikoin kuoppa (Turvesuontiellä 3 m).
Kannen vapaan pään ulkopuolella maa nostetaan siksi 12 metrin matkalle kannen pään korkeudesta
loivasti (1:4) laskevaksi penkereeksi, jos maa on 14 m päässä enintään 1,5 m kannen pään alapuolella
eli tie jatkuu kannen tasolla (`END_FILL`); tämä koskee myös tavallista korkeusmallia. Pelillinen tiili
tallennetaan vain, jos siinä avataan jotain; muuten käytetään tavallista nostettua tiiltä, ja jos
kaikki nostot avataan, alkuperäistä (`korkeus_peli_alkup` tiedostossa `sillat.json`). Muualla kannet
ja kuopat ovat täytettyinä. Sillan alta kulkeva tie näkyy siis sillan alla, ja
kannella kulkeva ajoneuvo pidetään kannen tasolla: 3D-siltojen kohdalla ladattujen siltaruutujen
kansista (`bridges.js`, `gameDecksAt`; enintään 1 m kannen reunan ulkopuolelle), muualla
kantakartan siltaviivoista. Raidesillalla juna ja raitiovaunu ovat aina kannella. Muut ajoneuvot
ovat kannella, jos ne kulkevat kannen suuntaisesti (alle 20°, kannen suunta lähimmästä kohdasta), ja
alla, jos ne kulkevat kannen poikki (yli 60°); vinossa, esim. liittymässä kääntyessä, ajoneuvo on
kannella, jos se tuli sillalle kannen korkeudelta. Aiemmin ratkaisi aina edellinen korkeus, jolloin
sillalle raon yli ajanut tai dataan sillalla ilmestynyt bussi sukelsi koko sillan ali: koko Espoon
bussiteiden simuloinnissa (2 m välein kumpaankin suuntaan kaistan kohdalla) kannen ja alla olevan
tien välillä vaihtelevia yli 1,2 m:n hyppyjä oli 111 kohdassa, nyt 5. Ei-siltateitä kulkee 3D-tiesillan
kannen suuntaisesti sen alla koko Espoossa vain 64 m (2 m:n pätkiä liittymien reunoilla). Jäljellä
olevista hypyistä useimmat (131 kohtaa) ovat korkeusmallin omia seinämiä, jotka ovat myös
nostetussa korkeusmallissa (esim. Tapiolantien työmaa). Aiemmin juna laskeutui avatun jänteen pohjalle,
jos rautatiesillan kohdalla ei ollut kantakartan siltaviivoja. Sillan kannella kulkevat viivat
(kantakartan reunaviivat sillan alueella yli 2 m alkuperäisen korkeusmallin yläpuolella sekä
siltaosuuksien kaistaviivat, raiteet ja suojatiet) jätetään maanpinnasta pois, samoin
kantakartan viivat, jotka ovat yli 2 m pelillisen maaston pinnan alapuolella (penkereen sisällä).
Viivat tarkistetaan 2 metrin välein, sillä esim. kävelysillan ääriviivan sivu voi olla yksi suora
jana, jonka molemmat päät ovat maan tasolla.

Metsissä on kartan keskipisteen ympärillä (600 m, zoomaustaso 15 ja lähempää) matalapolygonisia
3D-puita (oletuksena; pois paneelista Rakennukset → 3D-puut metsissä tai osoitteella `?puut=0`)
(`public/pelimaasto.js`): tasavälisen 4,5 metrin ruudukon joka toinen ruutu shakkilaudan tavoin
(puiden väli noin 6,4 m; harvennettu puoleen) satunnaisesti siirrettynä, puun korkeus puustoluokasta, matalammassa puustossa enimmäkseen lehtipuita (pyöreä
latvus) ja korkeammassa havupuita (kartio). Puita on tavallisesti noin 5 000 ja tiheässä metsässä
noin 22 000 (ennen harvennusta 40 000:n enimmäismäärä täyttyi), ja niiden korkeus haetaan
maastosta vähitellen. Kun keskipiste siirtyy 150 m, puut sijoitellaan uudelleen; edelliseltä
kerralta tutut puut (sama ruudukon kohta) pysyvät paikallaan, ja korkeus haetaan vain uusille,
jottei metsä välähdä liikkuessa. Puut piirretään instansseina joukkoliikenteen 3D-tasolle; piirto vei
ennen harvennusta noin 4 ms. Puut ovat maaston raskain osa: noin 0,35 miljoonaa (ennen 0,7 miljoonaa)
kolmiota joka kuvassa, noin 10 Mt ilmentymätietoja ja 150 metrin siirron jälkeen uudet
korkeuskyselyt; ilman niitä metsät näkyvät pelkkänä tekstuurina, mikä keventää hitaan puhelimen
käyttöä.

### Laatat ja lataus

Koko Espoon tarkka malli on noin 200 Mt, joten selain lataa siitä vain näkymän ympäriltä ja vapauttaa
kaukaiset osat. Kallistetussa näkymässä (esim. katutasolla, jossa näköala ulottuu horisonttiin)
MapLibre hakee ruudut sitä karkeampina, mitä kauempana ne ovat kamerasta (maaston korkeusmallin
kanssa MapLibre 4.7: lähteen tarkimmat ruudut noin kahden ruudun päähän, ja jokainen seuraava taso
kaksinkertaiseen etäisyyteen, kauimpana lähteen alin taso). Tarkkuus seuraa siis etäisyyttä:

- Pinta: MapLibre pyytää näkyvät ruudut (`peli://`) ja pitää omaa välimuistiaan. Työsäie hakee
  maalaukseen luokkaruudut (lähellä yksi tarkka, kauempana yksi välitason ruutu) ja pitää
  viimeksi käytettyjä muistissa enintään 40 Mt (tarkka ruutu purettuna 1 Mt). Jos MapLibre ei enää
  tarvitse ruutua (kartta siirtyi), maalaus perutaan ennen kuin se alkaa.
- Viivat ja nimet: vektoritiilet `public/tiles/pelimaasto` (tippecanoe; tasot 12–15, 1 360 tiiltä,
  10 Mt, tasolla 15 tarkkuus noin 7 cm). Karkeammissa tiilissä on vähemmän kohteita: tasoilla 12–13
  vain raiteet (näkyvät kauas), tasolla 14 lisäksi ajoradat, kevyen liikenteen väylät ja
  kaistaviivat (noin 2,4 km:n päähän) ja tasolla 15 kaikki (polut, suojatiet ja nimet). Lähteen alin
  taso on 12, jottei horisonttiin ulottuvassa näkymässä haeta kaukaista aluetta tason 14 tiilinä.
- Sillat: `public/tiles/pelisillat` tason 14 ruuduittain (noin 1,2 km; 663 siltaa 121 ruudussa,
  luettelo `public/data/pelimaasto_sillat.json`). Ruudut ladataan kameran ympäriltä 6 km:n päähän:
  alle 1,5 km:n päässä täysi malli (kaiteet, viivat ja pilarit), kauempana pelkkä kansi. Malleja
  rakennetaan enintään kaksi piirtokertaa kohden lähimmästä alkaen, ja ruutu vapautetaan, kun se on
  25 % rajaa kauempana (täysi malli vasta, kun kansi on valmis, jottei silta katoa välillä).
- Korkeusmalli: pelillisen tilan tiilet koko Espoosta vain siltojen kohdalla (ks. yllä).
- Välimuisti: tiiliosoitteissa on aineistoversio (`?v=`), joten Netlify antaa pelillisen maaston
  tiilille pitkän välimuistiajan (`netlify.toml`), ja selain ottaa jo haetut tiilet välimuistista
  kysymättä palvelimelta.

Mittaukset (headless Chrome samalla koneella, 1280 × 800; puhelin: 390 × 844, kolminkertainen
tarkkuus ja nelinkertaisesti hidastettu suoritin; ajo katutasolla reittiä pitkin: zoomaus 18,6,
kallistus 84°, 20 s;
keko: sivu ja työsäikeet yhteensä):

| | ennen (vain Otaniemi–Laajalahti) | jälkeen (koko Espoo) |
|---|---|---|
| Alkulataus pelillisellä maastolla (siirretty) | 14,6 Mt (puhelin 13,4 Mt) | 8,7 Mt (puhelin 7,6 Mt) |
| JS-keko alussa | 168 Mt (puhelin 176 Mt) | 86 Mt (puhelin 84 Mt) |
| Otaniemi katutasolla, ms/kuva (toistot) | 17,6–26,8 (puhelin 36) | 19,5–26,2 (puhelin 40) |
| Otaniemi katutasolla, työsäikeiden keko | 126 Mt (puhelin 120 Mt) | 29 Mt (puhelin 41 Mt) |
| Espoonlahti katutasolla, ms/kuva | 17,1–17,5 (ei tarkkaa mallia) | 20,9–21,4 (puhelin 37 → 49) |
| 40 s:n ajo Espoonlahdesta Leppävaaraan | ladattu 16 Mt | ladattu 31 Mt; siltaruutuja enintään 60, luokkaruutuja 38 (40 Mt) |

Samalla alueella piirto on yhtä raskas kuin ennen, mutta muistia kuluu selvästi vähemmän, koska
viivoja ja tarkkoja luokkaruutuja ei ladata kerralla. Uusilla alueilla tarkka malli maksaa noin 4 ms
kuvaa kohden. Kustannus tulee viivoista ja nimistä (piilotettuina 17,2 ms), kuten Otaniemessä ennenkin;
siltoja on lähellä noin 10 000–20 000 kolmiota.

## Maastoeditori

Korkeusmallissa on paikoin kuoppia, kohoumia ja piikkejä (esim. siltojen päissä tai vanhan
keilauksen kohdalla). Niitä korjataan käsin maastoeditorilla, joka toimii vain omalla koneella:

```bash
python3 editori.py
```

Avaa sitten http://localhost:8766. Editori tarvitsee numpyn ja Pillowin (kuten `build_data.py`).
Jos niitä ei ole asennettu, ne voi asentaa repon omaan ympäristöön, jota editori käyttää itse:

```bash
python3 -m venv .venv && .venv/bin/pip install numpy pillow
```

Editori näyttää saman kartan kuin `server.py`, ja sen oikeassa reunassa on editorin paneeli
(`editori/`). Palvelin lisää paneelin sivulle vain paikallisesti, joten Netlifyyn se ei päädy.

- **Työkalut** (näppäimet 1–6): Liiku (kartta toimii tavalliseen tapaan), Nosta ja Laske
  (määrän verran), Tasoita (vedon alkukohdan korkeudelle tai kiinteään tasoon; Alt+klikkaus
  poimii tason kartalta), Pehmennä (piikit ja kuopat ympäristön keskiarvoon, rinne säilyy) ja
  Palauta (alkuperäinen maanpinta siveltimen alueelta).
- **Sivellin**: säde (1–100 m, näppäimet `[` ja `]`) ja kovuus (keskeltä täysi vaikutus kovuus × säde
  -etäisyydelle, sitten pehmeä reuna). Klikkaus vaikuttaa ympyrän alueelle, veto nauhana.
- Kun työkalu on valittu, hiiren vasen painike maalaa eikä siirrä karttaa. Välilyönti pohjassa
  karttaa voi siirtää, oikea painike kääntää ja kallistaa, ja rulla zoomaa. Ctrl/Cmd+Z kumoaa,
  Ctrl/Cmd+Shift+Z tekee uudelleen (editorin käynnissä ollessa, enintään 300 vetoa taaksepäin).
  Aiempien istuntojen korjaukset saa pois Palauta-työkalulla.
- **Silta** (näppäin 7): klikkaus valitsee 3D-sillan osan (OSM:n siltaosuus; leveä silta on usein
  useita rinnakkaisia osia, esim. ajoradat ja kevyen liikenteen väylä). Valittu osa korostuu kannen
  korkeudella, ja sen päät on merkitty (A = alku, L = loppu). Osan voi poistaa (myös Delete), sen päitä
  voi jatkaa samalla korkeudella tai lyhentää metreittäin, ja päätuet voi ottaa pois tai lisätä.
  Korjaukset tallentuvat tiedostoon `public/data/siltakorjaukset.json`, ja kartta (`pelimaasto.js`)
  soveltaa ne siltaruutuja ladatessaan; osa tunnistetaan lajista ja alkuperäisten päiden sijainnista,
  joten korjaukset säilyvät, kun `build_data.py` tekee sillat uudelleen. Poistetun sillan kohdalla
  korkeusmallissa voi olla aukko (jänne on avattu 3D-siltaa varten), jonka voi täyttää Nosta- tai
  Tasoita-työkalulla.
- Rinnevarjostusta voi korostaa, jotta pienetkin muodot erottuvat, ja tämän istunnon vedot voi
  näyttää kartalla. Istunnon vedon voi näyttää listasta kartalla.
  Paneelissa näkyy osoittimen kohdan maanpinnan korkeus. 3D-rakennukset ja -puut kannattaa ottaa
  kartan paneelista pois maastoa korjattaessa.

Korjauksista tallennetaan vain lopputulos, ei vetoja. Jokaisesta korjatusta tarkimmasta tiilestä
(taso 15, noin 1,2 m pikseli) on erotustiili kansiossa `korjaukset/maasto/x/y.webp`: kuinka paljon
maanpintaa on nostettu tai laskettu pikseleittäin (Terrarium-koodaus, häviötön WebP; erotus on
suurimmaksi osaksi nollaa, joten tiili on pieni). Veto lasketaan nykyisen pinnan (pohja + erotus)
päälle ja tallennetaan uutena erotuksena, joten tiedostojen määrä ja koko riippuvat korjatusta
alueesta eivätkä vetojen määrästä. Pohja on se tiili, jonka kartta muuten hakisi (siltojen
kohdalla `build_data.py`:n nostama tai pelillinen tiili, muualla Mapterhornin alkuperäinen).
Pehmennys lukee myös naapuritiiliä, jottei tiilten saumaan jää porrasta.

Palvelin leipoo kartan tiilet saman tien (`scripts/maastokorjaus.py`): tarkimmat pohja + erotus ja
karkeammat tasot (14 ja 13) tarkimpien erotusten keskiarvona, joten pinta on sama kaikilla
tasoilla. Kartan tiilet ovat kansiossa `public/tiles/korkeuskorjaus` (häviötön WebP), ja
`public/data/maastokorjaukset.json` kertoo, mitkä tiilet on korjattu. Selain (`bridges.js`) hakee
niiden kohdalla korjatun tiilen ennen muita, ja editori hakee muuttuneet tiilet uudelleen.
Aiemmin vedot tallennettiin luetteloon `korjaukset/maasto.json`; editori ja `maastokorjaus.py`
muuntavat sen kerran erotustiiliksi.

**Julkaisu.** Paneelin Vie GitHubiin -nappi tekee commitin vain korjausten tiedostoista
(`korjaukset/`, `public/data/maastokorjaukset.json`, `public/tiles/korkeuskorjaus`,
`public/data/siltakorjaukset.json`) ja vie sen
nykyiseen haaraan. Netlify julkaisee ne, kun ne ovat `main`-haarassa. Saman voi tehdä myös gitillä.
Jos GitHubissa on uudempia muutoksia (esim. toiselta koneelta), aja ensin `git pull`.

**Aineistojen päivitys.** Erotukset ovat erillään `build_data.py`:n tiilistä, joten ne säilyvät:
`build_data.py` leipoo kartan tiilet uudelleen siltojen jälkeen uusien pohjatiilten päälle
(erotus lisätään uuteen pohjaan). Kaikki korjaukset voi leipoa uudelleen myös erikseen:

```bash
python3 scripts/maastokorjaus.py
```

## Rakenne

- `server.py`: paikallinen palvelin, joka jakaa `public/`-kansion ja välittää adsb.fi:n pyynnöt
- `editori.py` ja `editori/`: maastoeditori (vain paikallisesti): palvelin, paneeli ja sivellin
- `scripts/maastokorjaus.py`: maastoeditorin korjausten leipominen korkeusmallin tiiliin
- `netlify.toml`: julkaisuasetukset
- `scripts/build_data.py`: aineistojen lataus ja muunnos
- `public/layers.js`: tasojen, värien ja selitteiden määrittelyt
- `public/app.js`: kartta ja käyttöliittymä (MapLibre GL JS)
- `public/laatu.js`: automaattinen laatutaso hitaille koneille (kuvan tarkkuus ja animaation tahti)
- `public/transit.js`: reaaliaikaiset ajoneuvot, lentokoneet ja latauksessa olevat sähköautot, liikkeen tasoitus ja 3D-mallit (three.js)
- `public/ride.js`: kyytinäkymä: kulkuneuvon seuranta yläpuolelta menosuunta ylöspäin, zoomaus, kallistus ja kyytipalkki
- `public/pienkartta.js`: kyytinäkymän pienkartta oikeassa alakulmassa (OpenFreeMap): kulkuneuvon sijainti ja kuljettu matka
- `public/sijainti.js`: Seuraa sijaintiani -painike: oma sijainti, tarkkuusympyrä, kompassin tai menosuunnan mukaan kääntyvä kartta
- `public/metrotunnel.js`: metrotunnelien ja asemien sisäpuoli (käytössä vain kameran ollessa maan alla)
- `public/pelimaasto.js` ja `public/pelimaasto_worker.js`: maaston pinta (pelillinen maasto): maanpeiteluokat tekstuureina, viivat, 3D-sillat ruuduittain ja 3D-puut
- `public/bridges.js`: siltojen kohdalla valmiiksi nostetut ja maastoeditorilla korjatut korkeusmallin tiilet, sillan alla oleva maanpinta ja kannen korkeus ajoneuvoille
- `public/streams.js`: purot ja joet, virtaaman haku ja arviointi sekä virtausanimaatio
- `public/roofs.js`: kaltevat katot 3D-mallista (tiilien lataus, kolmioverkot, korkeus maastosta)
- `public/rails.js`: raideverkko, raiteelle kohdistus, raidetta pitkin kulku ja asemat
- `public/roads.js`: bussien ajotiet ja kohdistus menosuunnan oikealle kaistalle
- `public/landmarks.js`: maamerkkien 3D-mallit (Haukilahden vesitorni)
- `public/kelikamerat.js`: tieliikenteen kelikamerat (Digitraffic): kameramerkit, kuvat ja suurennos
- `public/liikennelaskurit.js`: liikennelaskurit: autojen LAM-pisteet (Digitraffic, MQTT) ja Espoon pyöräily- ja jalankulkulaskurit
- `public/lam.js`: LAM-pisteiden mittaukset yhteisenä syötteenä (yksi MQTT-yhteys liikennelaskureille ja liikennemallille)
- `public/liikennemalli.js`: mallinnettu autoliikenne kaikilla ajoteillä: LAM-ohjattu liikennemäärien sovitus, autojen simulointi kaistoittain, risteykset ja piirto lähikuvassa
- `public/sadetutka.js`: sadetutka pyöreäreunaisina alueina 60 m maanpinnan yläpuolella (three.js): oma väriskaala, pisarat ja voimakkuuden lukemat
