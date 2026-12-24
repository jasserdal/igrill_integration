# Weber iGrill Mini för Home Assistant

Experimentell version 0.1.0 för iGrill Mini och Mini V2. Integrationen använder Home Assistants Bluetooth-adapter och läser en temperaturgivare samt batterinivå lokalt. Ingen MQTT-server behövs.

**Status** – Testad med simulerade GATT-svar. Anslutning till en riktig Mini, Home Assistant och ESPHome-proxy återstår att verifiera. Vissa enheter kräver appautentisering även efter Bluetooth-parkoppling. Utan en giltig nyckel kan avläsningen då misslyckas. Ingen nyckel medföljer. Det experimentella nyckelläget bygger på ett antaget protokoll som behöver bekräftas med hårdvara.

## Installation med HACS

1. Kontrollera under **Inställningar → Enheter och tjänster → Bluetooth** att Home Assistant ser mini-PC:ns Bluetooth-adapter.
2. Öppna HACS och välj **⋮ → Anpassade arkiv** (Custom repositories). Lägg till `https://github.com/jasserdal/igrill_integration` som **Integration**.
3. Hämta **Weber iGrill Mini** och starta om Home Assistant.
4. Anslut givaren, slå på termometern nära datorn och koppla från Weber-appen. Stäng tillfälligt av telefonens Bluetooth om den återansluter.
5. Öppna **Inställningar → Enheter och tjänster**. Bekräfta den upptäckta enheten eller välj **Lägg till integration → Weber iGrill Mini** och välj eller skriv in Bluetooth-adressen.
6. Prova först med standardinställningarna. Uppgifterna sparas innan första anslutningen. Kontrollera att temperaturen verkligen visas och jämför med en känd temperatur.

Vid manuell installation kopierar du hela `custom_components/igrill_mini` till `/config/custom_components/igrill_mini`, startar om och fortsätter från steg 4.

## Avläsning och felsökning

- Temperaturen läses ungefär var tionde sekund och omvandlas till °C. Batteriet läses vid anslutning och därefter var femte minut om det finns tillgängligt.
- Urdragen givare ger otillgänglig temperatur. När termometern stängs av blir båda sensorerna otillgängliga efter nästa misslyckade avläsning. Integrationen försöker ansluta igen vid kommande uppdateringar.
- Om anslutningen misslyckas, kontrollera **Inställningar → System → Loggar** och sök efter `igrill_mini`. Vid fel om parkoppling eller kryptering, välj **Omkonfigurera** på integrationsposten och aktivera Bluetooth-parkoppling. Stöd för parkoppling beror på adaptern.
- Om appautentisering krävs kan du ange en giltig 16-byte appnyckel som 32 hexadecimala tecken i det maskerade fältet. Den lagras i Home Assistants konfiguration och kan ingå i säkerhetskopior. Dela aldrig nyckeln i en felrapport. Tomt fält vid omkonfigurering rensar nyckeln.
- För felsökning, ange Mini-modell, version av Home Assistant, adaptertyp och ett avidentifierat felmeddelande i [Issues](https://github.com/jasserdal/igrill_integration/issues).

## Bluetooth-proxy

Installera en [ESPHome Bluetooth-proxy](https://esphome.io/components/bluetooth_proxy/) med aktiva anslutningar (`bluetooth_proxy.active` satt till `true`) och en ledig anslutningsplats. Lägg till den i Home Assistant. Samma integrationspost används. Vid nästa anslutning väljer Home Assistants Bluetooth-hantering en tillgänglig väg. En aktiv session upptar en plats. Parkoppling kan behöva göras om när adaptern byts.

## Utveckling

Kör `python -m unittest discover -s tests -v` med Python 3.12 eller senare och paketet `cryptography` installerat. Testerna täcker protokolldata och metadata. De startar ingen Home Assistant-instans.

Referenser för tjänste-ID:n och mätvärden finns i [ESPHome iGrill](https://github.com/bendikwa/esphome-igrill) och [iGrill BLE](https://github.com/sanjay900/igrill). Anslutningshanteringen följer [Home Assistants Bluetooth-API](https://developers.home-assistant.io/docs/core/bluetooth/api/).
