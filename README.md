# UniFi Health for Indigo

**See how well your UniFi Wi-Fi is working from Indigo, and which settings are holding it back.**

**Version:** 0.15.4 | **Author:** CliveS & Claude | **Needs:** Indigo 2022.1 or later and a UniFi controller

**[Read the full guide](https://highsteads.github.io/UniFiHealth/)** — setting up, what everything means, and what to do when something goes wrong.

---

## What it does

This plugin lets [Indigo](https://www.indigodomo.com) keep an eye on a UniFi Wi-Fi network — not just whether each access point is up, but how well its radios are working. It talks straight to your UniFi controller over your home network, signing in with a local account, so no Ubiquiti cloud account is involved.

- **Sets itself up.** It creates a device for your controller and one for every access point, in a **UniFi Health** folder, and keeps the list in step as you add or remove access points.
- **Shows how each access point is doing** on 2.4, 5 and 6 GHz — its channel, how wide and how busy the channel is, how many devices are connected, and UniFi's own score for how well those connections are working.
- **Checks your Wi-Fi settings** for the common mistakes, such as a 40 MHz wide channel on 2.4 GHz, a radio set to full power, or a 2.4 GHz channel shared by more than two of your access points, and says which access point has which problem.
- **Notices when an access point restarts or drops off**, waiting out the short gaps of a firmware update so they do not raise false alarms.
- **Shows your internet connection's health** as UniFi sees it — the gateway's own speed test result, the delay to the internet, dropouts and your public internet address.
- **Spots slow spots** — an access point whose network cable runs slower than it could, devices on the oldest Wi-Fi standards, firmware updates waiting, and how many of the neighbours' networks share each channel.
- **Tells you who is home.** A phone you choose has a home or away state, and with Apple Home passing on the phone's location it can say "away" within seconds of leaving.
- **Sends one Pushover message with the cause** when an access point restarts or the controller shows **Unreachable**, if you use the Pushover plugin.
- **Restarts an access point, flashes its light** so you can find it, **or sets a band's transmit power**, from an Indigo action. It will not restart a console that is also your router, such as a Dream Router, because that would take the internet and the controller down with it, and it restarts any one access point at most once in ten minutes.
- **Never sends a command twice by mistake.** When the controller's reply to a command is lost, the Event Log says the command may have been carried out, and the next check shows what really happened, rather than the plugin sending it again blind. Transmit power is changed at most once in five minutes for a band, and each client command at most once a minute for a device.
- **Power-cycles a PoE port** on a UniFi switch or gateway, to restart a stuck camera or hub without a ladder, then checks what the switch reports afterwards, and says plainly when that cannot prove the port lost power. The port list names what each port feeds, and the plugin turns down a port that is the switch's own uplink, one that feeds another switch or gateway, and the one the Mac running Indigo hangs off.
- **Shows each switch and the ports you choose** — link and speed, PoE power, traffic and errors — with triggers when a port loses its link or gets it back. *Built from the documents, not yet proven.*
- **Blocks, unblocks or reconnects a Wi-Fi device** from an Indigo action, and shows which devices the controller has blocked. *Built from the documents, not yet proven.*
- **Signs in with a UniFi OS API key** if you have one, falling back to the username and password when the controller will not take it. *Built from the documents, not yet proven.*
- **Shows your gateway** on a device of its own: both internet ports and which one is in use, link speed, temperatures, CPU, memory, uptime and firmware, and a cellular backup's carrier and signal when one is fitted. It only reads; it changes nothing. **Proven here** on a UniFi Dream Router 7 (both internet ports, CPU, memory, temperature, uptime, firmware); the cellular backup readings are *built from the documents, not yet proven*.
- **Triggers that pick their device**, so "an access point restarted" can mean the loft one only, and four new ones: the internet line lost, the internet line back, a firmware update waiting, and a new device joining the network (on one Wi-Fi network if you like). Each runs once when the change happens, never when the plugin starts, and the internet line has to stay down, or back, for two checks before it counts. *Built from the documents, not yet proven.*
- **Finds, restarts and quietens switches and access points**: Locate a switch, turn a switch's or access point's light on or off, restart a switch, and disable or enable an access point. It will not restart the router, a switch other switches hang from, or the switch this Mac reaches the controller through (or a switch when it cannot tell), and it will not disable the last access point or the one this Mac uses. *Built from the documents, not yet proven.*
- **More about each client**: its address, name on the network, when it connected, its Wi-Fi speeds, and for a wired one the switch and port it is on. **Create Devices for All Clients** lists every client without a device first, and makes them only when you ask again. *Built from the documents, not yet proven.*
- **Shows a device's record in the Event Log**, with passwords and keys taken out and addresses half hidden, so you can send it in and help prove a model the plugin has not met.
- **A Site setting** on the controller device for a controller with more than one site. *Built from the documents, not yet proven.*
- **Listens to the controller's live event stream**, so a restart, a roam, radar, a PoE overload or an internet port failing over reaches Indigo as it happens, each with its own trigger, and a phone you follow is shown home or roaming without waiting for the next check. It only listens, it never signs in by itself, and the regular checks carry on if the controller will not offer it. *Built from the documents, not yet proven.*
- **Never change the network**, a setting that turns UniFi Health into a watcher only: every action that would change something is refused, with a line in the Event Log saying so.

## What it works with

The UniFi Network controller, on a UniFi console such as a Dream Machine or Dream Router, on a Cloud Key, or running on a computer. A console with its own Wi-Fi, such as the Dream Router, counts as an access point and gets a device of its own. I run it against a Dream Router.

Power Cycle PoE Port is **Proven here** on a UniFi US-8-60W switch: the switch accepts the request and the port really does lose power. Other UniFi switches, and gateways with PoE ports, are **built from the documents, not yet proven**, and a report of how it went on one would be welcome.

A UniFi OS console is **Proven here**, on a Dream Router 7 running UniFi Network 11. The older kinds of controller, a Cloud Key or the UniFi Network application on a computer, are **built from the documents, not yet proven**, and so is setting a minimum RSSI on each access point, which only UniFi Network 9 and earlier have. A report from anyone running one of those would be welcome.

The UniFi Switch and UniFi Switch Port devices, Block, Unblock and Reconnect Client, and API-key sign-in (all new in 0.12.0) are **built from the documents, not yet proven**: they follow the controller's documented fields and commands, checked against other projects' recorded payloads, and none has been seen on this house yet. The plugin says so once in the Event Log the first time each is used.

The December 2026 review added a few reads of its own that are also **built from the documents, not yet proven**: reading one device's record just before a command, picking up a fresh security token when the controller sends one, taking an older controller's or a two-step account's refusal of the sign-in as a refusal, telling a console from a plain access point by its device type, and counting the neighbours' networks on each band.

## Running beside durosity's UniFi plugin

UniFi Health runs happily alongside [durosity's UniFi plugin](https://github.com/durosity/Indigo-Unifi), which covers UniFi Protect cameras, Access door readers and Drive as well as the network, and does a fine job of them. If you use both, give each one its own local UniFi account or its own API key, so that one plugin signing in or out never disturbs the other's session, and so the controller's lockout after a few wrong passwords can only ever catch one of them.

## Installing

1. Go to the [Releases page](https://github.com/Highsteads/UniFiHealth/releases/latest) and download `UniFiHealth.indigoPlugin.zip`
2. Unzip the downloaded file — you will get `UniFiHealth.indigoPlugin`
3. Double-click `UniFiHealth.indigoPlugin` — Indigo will install it automatically

## Setting it up

1. Make a local account on your UniFi controller for the plugin, without two-step verification.
2. Create a **New Device**, choose **UniFi Health** and **UniFi Controller**, and fill in the controller's network address — the four numbers, such as `192.168.1.1`, that you type into a browser to reach it — with the account's username and password, or an API key. You can keep these in a settings file (`UNIFI_USERNAME`, `UNIFI_PASSWORD` or `UNIFI_API_KEY`) instead, and the guide shows how.
3. Within a minute the controller shows **Connected**, and a device appears for each access point in the **UniFi Health** folder.
4. To follow a phone, create a **UniFi WiFi Client** device and pick the phone from the list.

The [full guide](https://highsteads.github.io/UniFiHealth/) goes through each step, explains every setting, and covers what to do if something does not work.

## What's new

**v0.15.4** — The Event Log line for a rogue access point now gives the name of the network that was heard, such as `detected a rogue access point named "Next Door"`, so you can see whether it is one you know. It can be your own: on a UniFi Dream Router 7 the controller reported two of the house's own access points, for a hidden network that UniFi makes itself.

**v0.15.3** — A phone is no longer marked away because its geofence switch has no reading, is disabled or is in error. While the controller is silent the last answer holds, and Wi-Fi decides once it answers.

**v0.15.2** — Two figures put right. An access point's **Total Clients** is now what its own Wi-Fi radios hold, so a router no longer counts everything plugged into it by cable as its own. **Worst Client Satisfaction** looks at Wi-Fi devices only, and no longer shows 100 when none of them has a score. It keeps its last figure instead.

**v0.15.1** — A patch with comments in the code only. The two places that list port devices now say how they differ. Nothing the plugin does changes. The full list is in the changelog.

**v0.15.0** — UniFi Health can listen to the controller's **live event stream**: eighteen new **Live Event** triggers for a device restarting, losing contact or coming back, firmware updates, adoption, a switch overheating, a PoE overload, a rogue access point or DHCP server, radar, interference, a port blocked to stop a loop, an internet port failing over or coming back, a client roaming, a threat alert, an administrator signing in and a controller update, and a phone you follow shows as home as soon as the controller says it has joined. A **UniFi Switch Port** device can turn its port off and on and set its PoE to off, automatic or passive 24 V, changing only that one port and never a port profile, with the router, uplinks, ports with other UniFi devices behind them and this Mac's path all refused. Everything new is built from the documents and not yet proven on a real controller.

**v0.14.1** — The gateway's link speed now shows the speed of the cable the internet line runs over. On a broadband line that signs in with PPPoE, as many UK fibre lines do, it used to show the router's made-up 10,000 Mb/s for the sign-in itself. An internet port that is down now reads no speed instead of a leftover figure. **Proven here** on a UniFi Dream Router 7.

**v0.14.0** — A **UniFi Gateway** device for each gateway, read only: both internet ports and which is in use, link speed, temperatures, CPU, memory, uptime and firmware, and a cellular backup's details when one is fitted. Every trigger about one device can now be set to one device, and there are four new ones: **The Internet Line Was Lost**, **The Internet Line Came Back**, **A Firmware Update Is Waiting** and **A Client Joined the Network**, each run once per change and never at start-up. New actions **Locate Switch**, **Restart Switch**, **Light On**, **Light Off**, **Disable Access Point** and **Enable Access Point**, with the router, the last access point and the path to this Mac all refused. Clients show their address, network name, connected time, speeds and switch port, and **Create Devices for All Clients** lists before it makes. **Show a Device's Record in the Log** writes a masked record to help prove a new model. A **Site** setting on the controller, and a **Never change the network** setting that refuses every change. Everything new is built from the documents and not yet proven on a real network, and the Event Log says so the first time each part is used.

**v0.13.1** — Three small fixes found when the 0.13.0 work was checked again. A change the controller refuses now leads to a fresh sign-in at most once in five minutes, so a trigger that keeps asking an access point to flash its light cannot sign in over and over and get the account locked out. When the controller does not answer the API key check in time, the plugin signs in with the username and password instead of failing the whole check. A port device now notices when its switch is back, so the next time the switch drops out it gets its full grace time again.

**v0.13.0** — The first deep review of the whole plugin, and 102 faults put right. The one that mattered most: on a Dream Router or Dream Machine the router has its own access point device, and **Restart Access Point** sent to it would restart the whole router, internet and controller with it, so the plugin now refuses that and restarts any one access point at most once in ten minutes. When the controller's reply to a command is lost the plugin says it may have acted, waits and checks, and never sends it again blind. A problem with one access point, switch or client no longer stops the rest of the check, a device that was already offline stays off when the plugin restarts instead of showing On, and a missing reading is left alone rather than shown as 0. A console on a port other than 443 now works, auto-remove waits for three checks and half an hour and never acts on an empty or error answer, and the PoE port list names what each port feeds and refuses the port carrying this Mac or another switch. The full list is in the [version history](https://highsteads.github.io/UniFiHealth/changelog.html).

**v0.12.0** — A **UniFi Switch** device for each switch and a **UniFi Switch Port** device for each port you choose (the plugin menu's **Add Port Devices for a Switch...** makes them), with link, speed, PoE, traffic and error states, a flag for a gigabit port running at 100, and two new triggers for a port losing or regaining its link. **Block Client**, **Unblock Client** and **Reconnect Client** actions on a WiFi Client device, with a **Blocked on the Controller** state. An optional API key (`UNIFI_API_KEY`) for signing in. All of it is built from the documents and recorded payloads, not yet proven on this house, and the Event Log says so the first time each part is used.

**v0.11.1** — The first live power cycle, on a US-8-60W feeding a camera, worked: the port really did lose power and the camera restarted. But the plugin said it was sure on the strength of the switch's connect time, and that time turned out to be when the controller noticed the camera again, about a minute and a half after it had really come back. A camera that restarted by itself just before the request could show the same, so a connect time no longer counts as proof. On a switch that does not report how long a port's link has been up, such as the US-8-60W, a power cycle now always reads **may have lost power**, which is the honest answer rather than a fault. The power cycle itself is proven on the US-8-60W.

**v0.11.0** — A new action, **Power Cycle PoE Port**, cuts the power on one port of a UniFi switch or gateway for a few seconds, which restarts whatever is plugged in there. You pick the switch and the port from the controller's own list, which shows what is on each port and whether it is supplying power, and a port that is not supplying power is turned down before anything is sent. A UniFi switch says yes whether or not it acts, so the plugin then watches the port and says within five minutes whether it lost power and came back. Each port is asked at most once in five minutes and four times a day. While the controller is refusing sign-ins, nothing in the plugin signs in again, Test Connection and the menu items included. The action has been tested against answers recorded from a real switch, but not yet run on a live port.

**v0.10.2** — Housekeeping only: nothing changes in how the plugin works. The test files moved out of the plugin bundle into the repository's tests folder, so the bundle holds only what Indigo runs.

**v0.10.1** — A failed speed test on an internet port you do not use is no longer shown as your line's result. A gateway with two internet ports tests both, one after the other, and UniFi reports only the newest test, so a spare port with no cable made every morning's test read as failed with no speeds. Where the newest test failed, the plugin now looks through the gateway's stored tests and reports the one that measured a speed in the same run. A test that failed on the line you use is still reported as failed.

**v0.10.0** — The controller device has a new state, **Speedtest Result**, which carries the gateway's own word for its last internet speed test. A test that ends in an error comes back from the gateway as 0 down and 0 up, and until now those two noughts were all the plugin showed, so a failed test looked like a line running at nothing. The Event Log has one warning when a test first fails and one line when a later test works.

**v0.9.3** — One slow answer from the controller no longer puts a warning in the Event Log. A UDR7 sometimes takes 10 to 30 seconds to list its devices, about every half hour, and the plugin used to give up after 8 seconds and warn each time. It now waits up to 45 seconds for an answer, says nothing about a single missed check, and warns only when two checks in a row get no answer. The controller still shows **Unreachable** after three.

**v0.9.2** — A sign-in the controller refuses is no longer tried again every minute. If the username or password is wrong, or the controller has locked the account after too many wrong tries, the plugin waits 5 minutes, then 10, 20, 40 and at most 60 before asking again, because asking every minute keeps the controller's lockout going. The controller device shows **Sign-in refused**, and the Event Log says what to check.

**v0.9.1** — A phone that leaves home while the controller is not answering, during a UniFi Network update for example, now goes to away. Before, the geofence switch made the plugin look again at the controller's last answer, which still listed the phone, so it stayed home and its away was put back after the controller returned. Also, one trigger that fails no longer stops the others running, and a change to **Verify SSL** takes effect when you save it.

**v0.9.0** — A new action, **Set Access Point Transmit Power**, sets one band on one access point to Auto, Low, Medium, High or a power you choose in dBm. The plugin checks the controller kept the change, and turns down a band that is switched off rather than switching it back on.

**v0.8.2** — An access point with its 2.4 GHz radio switched off no longer counts towards a shared channel, and the settings check no longer looks at a radio that is off. Before, a switched-off radio could make a channel look shared by one access point too many.

**v0.8.1** — Far fewer "busy" lines in the Event Log. An access point's band is now judged on how busy it has been over the last 15 minutes, not on one reading, and has to calm down to 10 points below your warning level before it can warn again. A busy 2.4 GHz radio jumps up and down from one minute to the next, so the old rule warned hundreds of times a day for the same thing.

**v0.8.0** — The **Config Audit Found an Issue** and **An AP Band Went Over the Utilisation Threshold** triggers now run, once for each new problem. The **Log level** setting now works. A controller that stops answering now shows **Unreachable** after three failed checks, with its trigger and Pushover message. On UniFi Network 10 the settings check no longer reports a minimum signal level you cannot change, and **Apply Minimum RSSI** says plainly that the controller cannot take it.

Every version is listed in the [version history](https://highsteads.github.io/UniFiHealth/changelog.html).

## Acknowledgements

The way the plugin recognises the type of controller, signs in and keeps its session is adapted from [FlyingDiver's Indigo-miniUniFi](https://github.com/FlyingDiver/Indigo-miniUniFi), and the access point commands and support for a wide range of controllers were informed by [kw123's unifi plugin](https://github.com/kw123/unifi). Both are MIT-licensed. The switch and client commands were checked against [aiounifi](https://github.com/Kane610/aiounifi) and Durosity's UniFi project, both MIT-licensed, whose recorded switch row is the basis of the new tests. In 0.14.0 the gateway, access point, switch and client rows in the tests come from aiounifi's recorded fixtures; the cellular backup fields and the way the light and the disabled setting are written follow durosity's UniFi plugin, and the older gateway temperature fields kw123's plugin (both MIT). The live event stream's table of event names and its masked frame sender are adapted from [durosity's Indigo-Unifi](https://github.com/durosity/Indigo-Unifi), its recorded test messages are aiounifi's, and the fields inside each event were checked against [ioBroker.unifi-network](https://github.com/Scrounger/ioBroker.unifi-network) and [node-unifi](https://github.com/jens-maus/node-unifi) (all MIT). With thanks to all of them.

## Authors & licence

Vibed into existence by **CliveS**, who knew what he wanted, argued until he got it, and tested it on a real house. Typed at inhuman speed by **Claude** (Anthropic), who mostly did as it was told.

© 2026 CliveS · [MIT licence](LICENSE) — copy it, fork it, bend it, break it, fix it, ship it. If it breaks, you get to keep both pieces.
