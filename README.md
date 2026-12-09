# Culver's Flavor of the Day for Home Assistant

Track the published frozen custard schedule for one or more Culver's restaurants. 

## Disclaimer

This is an unofficial, community-developed Home Assistant integration. It is not affiliated with, endorsed by, or sponsored by Culver's. All Culver's trademarks, logos, images, and proprietary content remain the property of their respective owners. The MIT License applies only to the original software code in this repository.

## Install and add a restaurant

For a local install, copy the inner `custom_components/culvers_fotd` folder into the `custom_components` directory next to Home Assistant's `configuration.yaml`. Verify that both `custom_components/culvers_fotd/manifest.json` and `custom_components/culvers_fotd/config_flow.py` are present there, then restart Home Assistant. For a HACS install, add the repository under **HACS → Custom repositories** with the **Integration** type, download it, and restart.

1. In Home Assistant, open **Settings → Devices & services → Add integration** and select **Culver's Flavor of the Day**.
2. Enter a five-digit US ZIP code.
3. Choose a restaurant from the list. Locations appear nearest first within 15 straight-line miles of the ZIP code's center. Repeat for each restaurant you want to track.

If the integration is missing from **Add integration**, hard-refresh your browser and try the [direct setup link](https://my.home-assistant.io/redirect/config_flow_start/?domain=culvers_fotd). If setup still fails to open, check **Settings → System → Logs** for `culvers_fotd` or `manifest.json`. Home Assistant skips custom integrations in Safe Mode and Recovery Mode. [Home Assistant troubleshooting for new config flows](https://contributors.home-assistant.io/core/development/tips/#your-new-config-flow-does-not-show-up)

During setup, Zippopotam.us resolves the ZIP code and Culver's locator finds restaurants near those coordinates. Home Assistant saves the selected restaurant's identifier.

Each restaurant appears as a device with **Today's Flavor of the Day**, **Tomorrow's Flavor of the Day**, and **Flavor Forecast**. The sensors expose the food name, date, description, and image URL. Home Assistant can display the image as the entity picture. Open the **Calendar** panel to see the published dates the integration was able to read. If a date is missing, its sensor reports **Unknown**.

Older YAML entries are imported on startup. Once you see the restaurant under **Devices & services**, you can remove its old YAML. If an automation uses the original sensor entity ID, update it to use the new Today sensor or rename the new sensor to match.

## Refresh and storage

The integration saves each restaurant's date-to-flavor schedule and flavor metadata in Home Assistant's persistent storage. On a normal refresh it fetches the restaurant page about once every 24 hours. If the page omits descriptions or images, it may fetch up to two detail pages per daily refresh and save those results for reuse. The sensors roll over at midnight using Home Assistant's configured time zone. Displaying a picture in a dashboard can cause the client to fetch that image from Culver's CDN.

The calendar contains only dates Culver's publishes that the integration can read. It can include both the current and next month when those dates are available. During an outage previously cached dates remain usable. The integration slows its requests after a failed refresh and waits at least 24 hours after a rate-limit response.

## Example Usage
This is an entity badge that I would recommend for your dashboard. It shows a preview picture of the Flavor of the Day. It also sets a tap action that shows the full picture and the description of the custard. This does require the [HACS Browser Mod Integration](https://github.com/thomasloven/hass-browser_mod) to work. Remember to swap out the example entity for your own.
```
type: entity
show_name: false
show_state: true
show_icon: true
color: light-blue
icon: mdi:ice-cream
show_entity_picture: true
entity: sensor.YOUR_ENTITY
tap_action:
  action: fire-dom-event
  browser_mod:
    service: browser_mod.popup
    data:
      title: Flavor of the Day
      content:
        type: markdown
        content: >
          {% set sensor =
          'sensor.YOUR_ENTITY'
          %}
          <center>
            <img src="{{ state_attr(sensor, 'entity_picture') }}" width="200">
            <h2>{{ states(sensor) }}</h2>
            {{ state_attr(sensor, 'description') }}
          </center>
```
![Example Usage Demo Photo #1](example_usage_demo_picture.png.png)
