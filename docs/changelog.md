---
title: Version history
nav_order: 9
---

# Version history

The newest version is at the top.

## 0.15.4 — 2 January 2027

- **A rogue access point is named.** The Event Log line for a rogue access point now gives the name of the network that was heard, such as `detected a rogue access point named "Next Door"`, so you can see whether it is one you know. It can be your own: on a UniFi Dream Router 7 the controller reported two of the house's own access points, for a hidden network that UniFi makes itself. **Last Controller Event** gives the name too.
- **A second name is not hidden by the first.** The plugin writes one line in ten minutes for the same event on the same device. For rogue access points it now goes by the name as well, up to five names from one device in ten minutes.
- The name comes from the controller's own message, read on a real Dream Router 7. When the message holds no name the line reads as before.

## 0.15.3 — 28 December 2026

- **A geofence switch that cannot be read no longer counts as "away".** A switch with no reading, disabled or in error was taken as off, so a phone could be marked away while the controller was not answering. It is now taken as unknown. The last answer holds while the controller is silent, and Wi-Fi decides while it answers.
- **What this changes for you.** While the switch gives no reading, a real departure is noticed after the usual away minutes on Wi-Fi alone. A switch that breaks while it is on no longer keeps a sleeping phone at home.

## 0.15.2 — 22 December 2026

Two figures put right. An access point's **Total Clients** is now what its own Wi-Fi radios hold, so a router no longer counts everything plugged into it by cable as its own. **Worst Client Satisfaction** looks at Wi-Fi devices only, and no longer shows 100 when none of them has a score. It keeps its last figure instead.

## 0.15.1 — 18 December 2026

A patch with comments only. Adding port devices and the trigger's port list check for existing port devices differently, and each now says so in the code. Nothing the plugin does changes.

## 0.15.0 — 17 December 2026

**The controller's live events.** UniFi Health can now listen to the controller's live event stream, one connection that stays open and tells Indigo what happens as it happens instead of at the next check. There are eighteen new triggers, all named "Live Event:", for a device restarting, losing contact or coming back, a firmware update finishing or failing, a device being adopted, a switch overheating, a PoE overload, a rogue access point or DHCP server, radar, interference, a port blocked to stop a loop, an internet port failing over or coming back, a client roaming, a threat alert, an administrator signing in and a controller update. Each can be set to one device or left on any, and each runs once for each event however often the controller sends it. A phone you follow is now shown home as soon as the controller says it has joined, because the news brings the next check forward. The stream only listens, never signs in by itself and uses the Site set on the controller device, and the regular checks carry on exactly as before if the controller will not offer it. The controller device gains five states: Event Stream State, Event Stream State Since, Last Controller Event, Controller Events Today, and the time of the newest event, which the plugin keeps so that no event is handled twice, there is a new setting, Listen for controller events, which is on to start with, and Show Event Stream Status in the plugin menu says what the controller has sent. All of this is built from the documents, not yet proven, and the Event Log says so the first time the stream connects. The event names and the way frames are sent are adapted from durosity's Indigo-Unifi, the test recordings are aiounifi's, and the field names were checked against ioBroker.unifi-network and node-unifi, all MIT.

**Switch ports off and on, and PoE mode.** A UniFi Switch Port device can now turn its port off and on, and set its PoE to off, automatic or passive 24 V where the port offers it. Three matching actions let you pick any switch and port from the controller's lists. The plugin reads the switch's port settings fresh, changes only that one port and sends the rest back exactly as it found them, so other ports, and the port's own network and VLAN settings, are never touched, and it never changes a port profile. Afterwards it reads the switch back and says in the Event Log what the controller now shows. No port on the router is changed at all. Turning a port off, PoE off, passive 24 V, and automatic on a port now on passive 24 V or passthrough are also refused on the switch's own uplink, a port with another UniFi device behind it, and the ports the computer running Indigo or the controller reach the network through, and once one has gone through, the same port is not cut again for ten minutes. Turning a port back on, or PoE from off back to automatic, is never held back by those checks. Two new states show whether the port is turned on and its PoE mode in words. These changes are built from the documents and not yet proven on a real switch, apart from the PoE mode field, which was read on a real US-8-60W.

**The internet line.** An internet check that says nothing either way no longer resets the count towards Internet Line Lost, so error, unknown, error now counts as two errors in a row.

## 0.14.1 — 17 December 2026

**The gateway's link speed is the cable's.** On a broadband line that signs in with PPPoE, as many UK fibre lines do, the line runs over a software link the router calls ppp0, and a UniFi Dream Router 7 reports 10,000 Mb/s for it whatever the cable does. The gateway's **Internet Link Speed** now comes from the port the line runs over, which UniFi names in its record, or failing that from the internet port in use, so this house's line reads 1,000 Mb/s, the speed of the cable to the fibre box. A line that runs straight over a port keeps the figure it had. An internet port that is down now reads no speed, not a leftover figure (the Dream Router's empty fibre socket read 10). **Proven here** on a UniFi Dream Router 7.

## 0.14.0 — 16 December 2026

**A gateway device, triggers that pick their device, more controls for switches and access points, fuller clients, a record dump, a Site setting, and a setting that turns the plugin into a watcher only.** Everything in this version is **built from the documents, not yet proven** on a real network: the field names come from the controller's documented commands and from rows recorded in aiounifi's tests (MIT), and the Event Log says so once the first time each part is used.

- **UniFi Gateway device.** Made like the switches (setting **Auto-create gateway devices**, ticked to start with). Both internet ports and which one is in use, link speed, temperatures, CPU, memory, uptime and firmware, and a cellular backup's state, carrier, technology and signal when one is fitted (field names from durosity's UniFi plugin, MIT). It only reads. The controller device keeps all its own states.
- **Triggers can pick their device.** Every trigger about one device has a device list, with **any** to start with; triggers made before 0.14.0 still run for any device. The port triggers keep their port list.
- **Four new triggers:** **The Internet Line Was Lost**, **The Internet Line Came Back**, **A Firmware Update Is Waiting** (access point, switch or gateway) and **A Client Joined the Network** (optionally on one Wi-Fi network, and only for devices never seen before, to start with). Each runs once per change, never on the first reading after a start; the internet line must hold its new state for two checks in a row, so one bad check gives no lost-and-back pair; a known device coming back is only a debug line; and a wave of more than ten devices joining at once counts only the never-seen ones.
- **Switch and access point controls.** **Locate Switch** and **Stop Locating Switch**; **Light On**, **Light Off** and **Light Follows the Site Setting** on an access point or switch, read back and held to once a minute; **Restart Switch**, refused for the router, the controller's own address, a switch not connected, one other switches hang from, and the one this Mac reaches the controller through, and also when the controller does not say which switch this Mac is on, and held to once in ten minutes; **Disable Access Point** and **Enable Access Point**, with Disable refused for the router, the only connected access point and the one this Mac uses, and the Event Log saying how many clients it cut off. A lost reply says "may have", is read back, and is never sent again. The light and the disabled setting are written the way durosity's and kw123's plugins write them (both MIT), through the device's `upd` record, and through `rest/device` on an older controller.
- **Fuller client devices:** address, network name, when it connected and for how long, Wi-Fi receive and transmit speeds, and for a device on a cable its link speed, switch and port. **Create Devices for All Clients...** lists the clients with no device first, and makes them only when **List only** is unticked.
- **Show a Device's Record in the Log**, on the plugin menu and as an action, for an access point, switch, gateway or client. Passwords, keys, tokens, serial numbers, `x_` fields and map positions are taken out; each MAC keeps only its maker's half, with or without colons, and each address its first two numbers. The light actions and this one list every UniFi Health device, because Indigo cannot list two kinds at once, and a device of the wrong kind is refused in words.
- **Site** on the controller device, **default** to start with, used in every request. Not proven: this house has one site.
- **Never change the network**, a plugin setting, unticked to start with. Ticked, every change the plugin could make is refused before it is sent, checked in the one place every change goes out, and the Event Log says so.
- SQL Logger skips the gateway's uptimes and summaries and the clients' connected time and Wi-Fi rates, which change at every check. A light or disable change that could not be read back says so in the controller's own words, and a failed read before the change means nothing was sent.
- New tests for every part, built from aiounifi's recorded rows (with made-up addresses) and durosity's field names.

## 0.13.1 — 16 December 2026

**Three fixes found when the 0.13.0 work was checked again by a second reader.**

- **A refused change signs in again at most once in five minutes.** In 0.13.0 a write the controller refused led to a fresh sign-in every time. Locate and Stop Locating have no wait of their own, so a trigger that ran them over and over against a controller refusing changes could sign in on every run and get the account locked out for a while. Inside the five minutes the refusal is simply reported.
- **No answer to the API key check falls back to the password.** When the controller is slow to answer the key check and a username and password are set, the plugin now signs in with those, as it does when the key is refused, and says so once. The key is tried again at the next sign-in.
- **A port device clears its switch's offline time when the switch is back.** Before, only a switch or access point device did that, so with port devices alone a second drop-out could start with no grace time and report every port as lost.
- Comments in the code that named 0.12.1 now say 0.13.0, the version those changes were released in.
- **Built from the documents, not yet proven:** none of these has been seen on a real controller yet.

## 0.13.0 — 16 December 2026

**The first deep review of the whole plugin: 102 faults found by six readers, each checked by a second reader, all put right but a few noted below.**

- **Restart Access Point is refused on a console that is also the router** (a Dream Router or Dream Machine, or the controller's own address), because it would restart the internet and the controller too. It is refused for an access point that is not connected, and any one access point is restarted at most once in ten minutes. Locate still works on a console.
- **A lost reply is not a failure.** When the controller's answer to a restart, block, unblock, reconnect, transmit power or minimum RSSI change is lost, the Event Log says it may have acted, the wait is started, and the plugin reads the result back instead of sending it again. A change the controller accepted but could not be read back says so, rather than "not changed".
- **Transmit power** is changed at most once in five minutes per access point and band, reads only that access point, and never signs in from the action. **Client commands** keep their one-minute wait, and the PoE and client limits now survive a restart.
- **Power Cycle PoE Port** names the access points and switches each port feeds, and refuses a port that feeds another switch or gateway, the switch's own uplink, or the port carrying this Mac. A switch the controller shows as not connected is refused.
- **Blocking a client is refused** when the plugin cannot read this Mac's own addresses, and for the controller's own address. A new **Blocked State Known** state says whether **Blocked on the Controller** has been read yet.
- **One bad reading no longer stops the check.** Each controller, access point, client, switch and port is checked on its own, with one warning per kind of fault. A controller answer that cannot be used counts as a failed check.
- **An access point or switch that was offline stays off after a restart**, instead of reading On for the grace period and then reporting the old outage again.
- **Missing readings are left alone**: signal, satisfaction, latency and gateway figures that the controller did not send are no longer written as 0, and a missing uptime is no longer taken as a reboot. Summaries read as sentences.
- **Auto-remove** waits for three checks and half an hour, warns before deleting, keeps a device another object uses, and never acts on an empty list or an error answer.
- **An error answer is an error.** A reply that says error, or has no list in it, is no longer read as an empty network.
- **Sign-in:** a console on a port other than 443 works; host, port and Verify SSL are checked when you save; a wrong legacy password and an account that needs two-step verification are refusals in plain words; a single 403 no longer puts an API key on hold for good; the CSRF token is kept fresh and a refused write signs in again once.
- **Save without configuring** leaves the controller quiet: its status reads Not configured, with no warning or Unreachable trigger at every check.
- **Presence:** with no geofence, a phone has to be missing from two checks in a row before it counts as away.
- **Triggers** that run at every check now say so in their names, and **WLAN Not OK** fires only on a real verdict on a site with access points.
- **Settings:** numbers in the plugin's settings, the access point, client, switch and port dialogs, and the minimum RSSI menu items (now with a controller choice, a stated -94 to -60 dBm range and a dry run ticked to start with) are checked when you save.
- **Neighbouring networks** are counted per band, and per access point where the controller says which one heard them. Roll-ups count only access points that are online and radios that are on.
- SQL Logger is told to skip the switch and port summaries as well as the others.
- **Built from the documents, not yet proven:** the single-device read, the refreshed CSRF token, the legacy and two-step refusals, the console's row type and the neighbour fields per band. None of these has been seen on a real controller yet; please tell me if one misbehaves.
- **Left as it is:** the satisfaction trigger can still run from the geofence on the last check's reading (the guide says so).

## 0.12.0 — 10 December 2026

**Switches and their ports, client block and reconnect, and signing in with an API key.** All of it is **built from the documents, not yet proven**: it follows the controller's documented fields and commands as other projects' tests record them, and none of it has been seen on this house's controller or switches yet. The Event Log says so once, the first time each part is used, and asks for a report.

- **A UniFi Switch device** for each switch, made automatically like the access points (a new **Auto-create switch devices** setting, ticked to start with, and **Discover / Create AP and Switch Devices** makes them whenever you ask). It shows the link, the ports with a link, PoE power against the switch's budget, CPU, memory, temperature where there is a sensor, firmware, clients and the uplink with a flag when it runs slower than it could. It goes off only after the **AP offline grace** time, and is removed when UniFi forgets the switch, by the same rules and the same setting as an access point.
- **A UniFi Switch Port device** for each port you choose, with **Add Port Devices for a Switch...** in the plugin menu making them for the PoE ports, the ports with a link, or all of them. It shows the link, its speed, a flag when a gigabit port has linked at 100 or less, PoE mode and watts, traffic in kilobytes a second, errors, the link-down count and the clients on the port. Its on and off state is the link. The plugin never makes port devices by itself.
- **Two new triggers**, **A Switch Port Lost Its Link** and **A Switch Port Link Came Back**, for any port or one chosen port. They run only on a change between up and down. A first reading, a restart, or a whole switch dropping off the controller runs nothing, because the ports of a switch that is not connected are old readings.
- **A new action, Power Cycle This Port (PoE)**, on a port device. It is the existing **Power Cycle PoE Port** for that port, with the same refusals, limits and follow-up.
- **Block Client, Unblock Client and Reconnect Client** on a UniFi WiFi Client device. The controller says yes whether or not it acts, so after a block or unblock the plugin reads its records back and says whether they show the change. A UniFi device on your network and the computer running Indigo are never blocked. Each command is sent at most once a minute for a device, and none is sent while the controller is refusing sign-ins or not answering.
- **A Blocked on the Controller state** on the WiFi Client device, read from the controller's records every five minutes (only while such a device exists) and straight after a block or unblock. The device list in the dialog also shows a blocked device that is not connected, marked **(blocked)**, so you can pick it to unblock it.
- **An optional API key**, `UNIFI_API_KEY` in the settings file or the controller device's new **API key** box. It is tried first. If the controller refuses it for the plugin's requests, the username and password are used when they are set, and the Event Log says which was used. A refusal on a key with no password is shown as **Sign-in refused** with words that name the key. A 429 is never answered with a password. The dialog accepts a key in place of a username and password.
- SQL Logger is told to skip the two summary texts on the new devices, as it is for the other types.
- Thanks to the [aiounifi](https://github.com/Kane610/aiounifi) and Durosity projects (both MIT licence), whose recorded switch row and client commands the new tests and code are checked against.

## 0.11.1 — 8 December 2026

**The switch's connect time no longer counts as proof that a port lost power.**

- The first live run, on a US-8-60W switch feeding a Dahua camera, worked: the port really did lose power, and the camera stopped answering for about half a minute while it restarted. Power Cycle PoE Port is now **Proven here** on the US-8-60W: the switch accepts the request and the port really does cycle.
- But the plugin reported it as **lost power and came back**, on the strength of the switch's connect time for the port. That time turned out to be when the controller noticed the camera again, which was about a minute and a half after its link had really come back, not when the link came up. A camera that restarted by itself just before the request could show a connect time well after it, so a connect time cannot prove a cycle. The same goes for how long the controller says a device on the port has been connected.
- Now the switch's connect time and a device's connected time read **may have** at most, as do the link-down counter, the link going down and the power going off. Only how long the port's own link has been up, on switches that report it, can prove a cycle, and that has not yet been seen on a live cycle.
- On switches that give no port uptime, such as the US-8-60W, a power cycle always reads **may have lost power**. That is the honest answer, not a fault: nothing the switch reports can show the drop came after the request rather than just before it. The live run now reads "may have lost power (the switch counted the link going down)".
- An old connect time no longer hides a change either. On the live run it stayed months old for a minute and a half after the port had cycled.

## 0.11.0 — 7 December 2026

**Power Cycle PoE Port**, a new action.

- It asks a UniFi switch, or a gateway with PoE ports, to cut the power on one port for a few seconds, which restarts whatever is plugged in there: a camera, a Zigbee hub, an access point.
- You pick the switch or gateway from the devices the controller reports, then the port. The port list shows what the controller says is on each port and whether it is supplying power, so there is no address to type and get wrong.
- A port with no PoE, with its PoE switched off, or with nothing drawing power is turned down before anything is sent. The dialog says so when you save it, and the action says so again when it runs, in case things have changed since. A UniFi switch refuses that last kind of port itself, and the plugin now passes on any refusal from the controller in plain words rather than as "HTTP 400".
- A UniFi switch says yes to the request whether or not it acts on it, so the Event Log says the port was **asked**. The plugin then watches the next few checks and says within five minutes whether the port lost power and came back, lost power and has not come back, may have lost power, showed no sign of losing power, or could not be checked because the controller stopped answering. Proof has to be a time the switch itself reports, such as when the port's link came up again, and it must fall more than 60 seconds after the request, because the controller's figures can be 30 seconds old and its clock 30 seconds out. A link seen down, the power seen off or another link drop counted is only "may have", and counts for nothing when the port's own times show its link has been up since before the request. A time inside that margin that could still be after the request reads as "may have" too. So a device that is back within about a minute reads as "may have lost power", or within about a minute and a half where the switch reports only how long the link has been up and the controller is slow to answer, and no rule can rule out a link that dropped by itself just before the request. How the switch's connect time and link uptime move across a power cycle has not yet been seen on a live switch. A check is dated from when the plugin asked the controller, not from when the answer came. Just before sending, the plugin reads that switch once more, without signing in and for five seconds at most, and does not send if the port has stopped supplying power since. If that read fails, the last regular check stands in. A link that drops by itself in the same few minutes looks the same as a power cut, so the log says what it saw.
- If the connection to the controller has just been closed, a sign-in would be needed while sign-ins are on hold, or a sign-in it needed failed, the request is not sent, and the log says so plainly. It does not count toward the limits.
- Each port is asked at most once in five minutes and four times in 24 hours, so a trigger cannot cut a port in a loop. A request the switch turned away counts toward the five minutes too.
- Nothing is sent while the controller is refusing sign-ins or not answering, and the action uses the plugin's existing connection rather than signing in again. Nothing signs in while the plugin is waiting after a refused sign-in. Before, **Restart Access Point**, **Locate Access Point**, **Stop Locating Access Point**, **Set Access Point Transmit Power**, the minimum RSSI menu items and **Test Connection** each signed in again, which kept a locked account locked. Now each one says it is waiting and sends nothing, and a refusal any of them meets starts the wait. So does a refusal met by the plugin's own checks part-way through, and a check that was under way when an action's sign-in was refused leaves the wait alone. The three access point actions also wait while the controller is not answering.
- Tested against answers recorded from a real UniFi switch. The request is the one my own house script has used since August 2026, but the action itself has not yet been run on a live port. (It has since: see 0.11.1.)
- The **How it works** page no longer says the plugin waits only eight seconds for an answer, or that it changes only three things on the controller.

## 0.10.2 — 30 November 2026

Housekeeping only: nothing changes in how the plugin works. The test files moved out of the plugin bundle into the repository's tests folder, so the bundle holds only what Indigo runs.

## 0.10.1 — 26 November 2026

**A failed test on an internet port you do not use is not your line's result.**

- A gateway with two internet ports runs its speed test on both, one after the other, and UniFi reports only the newest test. On a UDR7 with nothing plugged into the second port, the daily 6am run tested the working line first and the empty port about a minute later. From then until the next test the plugin showed a failed test and no speeds, and 0.10.0 put a warning in the Event Log about it, although the line had just measured 822 down.
- Where the newest test failed, the plugin now reads the gateway's stored tests. If one that measured a speed ran in the ten minutes before the failed test, or after it, the plugin reports that one: its speeds, its age, and **Speedtest Result** "Success".
- A test that fails with no working test beside it is still reported as failed, with the warning.
- The gateway is asked for its stored tests once for each failed test, not at every check. A controller that does not keep them (an older or self-hosted one) is reported as before.

## 0.10.0 — 26 November 2026

**The speed test's own result is a state.**

- The controller device has a new state, **Speedtest Result**. It holds the gateway's own word for its last internet speed test. It is blank if your controller does not send one.
- A speed test that ends in an error comes back from the gateway as 0 down and 0 up, with the word "Error" beside them. The plugin used to publish the two noughts and drop the word, so a failed test read as a line running at nothing. Found on a UDR7 whose 6am test had failed.
- The Event Log has one warning when a test first fails, with the time it ran, and one line when a later test works. Neither is repeated at each check, or when the plugin restarts.
- **Speedtest Down** and **Speedtest Up** are unchanged: they still read 0 after a failed test. Use **Speedtest Result** in a trigger or on a control page to tell a failed test from a slow line.
- "Error" is the only word seen so far from a real gateway. Any word with "error" or "fail" in it counts as a failed test.

## 0.9.3 — 19 November 2026

**One slow answer is no longer a warning.**

- A UDR7 sometimes takes far longer than usual to list its devices: 26 seconds and 11 seconds in 150 checks over 75 minutes, about half an hour apart, while every other answer came in under a third of a second. The plugin gave up after 8 seconds, so each of those became a warning in the Event Log that said "Read timed out".
- The plugin now waits up to 45 seconds for an answer. It still gives up after 8 seconds if it cannot connect at all.
- A single check that gets no answer is not logged as a warning. The warning comes when a second check in a row fails, and the log says when the controller answers again after that.
- The controller device still shows **Unreachable** only after three checks in a row get no answer.

## 0.9.2 — 17 November 2026

**A refused sign-in is no longer tried again every minute.**

- If the controller turns the username or password away, the plugin now waits before it asks again: 5 minutes, then 10, 20, 40, and at most 60. Before, it asked at every check, once a minute. A UniFi console locks an account after several wrong sign-ins, and each further try kept that lock going, so even a corrected password was refused until the plugin was stopped. This was found when a router was replaced and its password changed.
- The controller device shows **Sign-in refused**, where before it showed **Unreachable**. The controller did answer; it said no.
- The Event Log has one warning for each try, in plain words: whether the password is wrong or the account is locked, what to check, and when the next try is.
- **The UniFi Controller Became Unreachable** trigger and the Pushover message run once when the sign-in is first refused, not at every check.
- Restarting the plugin, or the controller device, tries again at once. Do that after you correct the password.

## 0.9.1 — 5 October 2026

- **A phone that leaves during a controller outage goes away.** While the controller was not answering, during a UniFi Network update for example, a geofence switch turning off made the plugin look again at the controller's last answer. That answer still listed the phone, so the person stayed home, and the plugin also treated the phone as just seen, which held back the real away for the **Presence: away after (minutes)** setting once the controller came back. Now, while the controller is not answering, the geofence switch decides on its own, and the plugin never treats the phone as seen unless the controller has just said so. Without a geofence switch, presence stays as it was until the controller answers.
- **One trigger that fails no longer stops the others.** If running one trigger went wrong, the rest of the triggers for the same event were skipped, and so was the rest of that check. Each now runs on its own, and a failure puts one warning in the Event Log.
- **Verify SSL takes effect when you save it.** Before, a change to it waited until the plugin next restarted.

## 0.9.0 — 5 October 2026

**Set Access Point Transmit Power**, a new action. Choose an access point, a band (2.4, 5 or 6 GHz) and a power: Auto, Low, Medium, High, or Custom with a figure in dBm from 1 to 30.

- The plugin changes only that band and leaves the access point's other settings alone.
- It reads the setting back afterwards and says in the Event Log whether the controller kept it. The controller sometimes accepts a change and quietly ignores it, so the plugin checks.
- A band you have switched off is left off. Setting its power would switch it back on, so the action says so and changes nothing.
- The access point restarts that radio to apply the change, so the devices on it reconnect within a minute or two.
- On some access points Auto already runs at full power. On a U7 Pro, for example, Auto and High both transmit at 16 dBm on 2.4 GHz, so High gains nothing there.

## 0.8.2 — 29 September 2026

A radio that is switched off no longer counts. An access point keeps reporting a 2.4 GHz channel while its 2.4 GHz radio is off, because it still listens, so the settings check counted it as sharing that channel and could report "shared by 3 APs" when only two were using it. It also checked the switched-off radio's width and power. The check now skips any radio you have turned off.

## 0.8.1 — 29 September 2026

Far fewer "busy" lines in the Event Log.

- **A band is judged on the last 15 minutes, not one reading.** A busy 2.4 GHz radio jumps between about 60% and 99% from one minute to the next, so 0.8.0 warned every time it climbed back over your warning level: about 280 lines a day on a house with six access points. The line and the **An AP Band Went Over the Utilisation Threshold** trigger now look at the average over the last 15 minutes. The same fortnight replayed under the new rule gives about seven a day.
- **It has to calm down properly before it can warn again.** The average must drop 10 points below your warning level, up from 5.
- After the plugin starts, a band needs about ten minutes of readings before it can warn.

## 0.8.0 — 27 September 2026

A tidy-up of the things I found wrong while writing this guide.

- **Two triggers now work.** **Config Audit Found an Issue** runs when the settings check finds a new problem on an access point, and **An AP Band Went Over the Utilisation Threshold** runs when a band gets busier than your warning level. Each runs once when the problem appears, not at every check, and restarting the plugin does not run them again for problems it already knew about. A band has to drop five points below the level before it can run the trigger again, so one sitting right on the line does not keep setting it off.
- **The Log level setting now does something.** Choose Debug to see everything, or Warning or Error for a quieter log.
- **A controller that stops answering now shows Unreachable.** Before, once the plugin had signed in, a controller that went quiet kept showing **Connected** and nothing told you. Now three failed checks in a row mark it **Unreachable**, which runs its trigger and sends the Pushover message if you use them. One slow answer on its own still only puts a line in the log. While the controller is down, the access points and phones keep what they last showed, rather than being worked out again from its last answer.
- **Minimum signal level on UniFi Network 10.** UniFi Network 10 no longer has a minimum signal level on each access point. The settings check no longer reports **2.4GHz min-RSSI off** there, since there is nothing you could change to clear it, and **Apply Minimum RSSI** now says so in one line and sends nothing, rather than listing every access point as failed. On older versions it works as before, and 2.4 GHz is no longer turned away.
- **Controller Version** is read again each time the plugin starts, so it shows the new version after you update the controller.
- The plugin now comes with an example settings file, `IndigoSecrets_example.py`, holding the names of the settings it reads.

## 0.7.4 — 23 September 2026

The access points and the UniFi WiFi Client devices stop filling SQL Logger's history. Each access point reports its uptime at every check and rewrites its summary and its list of connected devices at most, and each client records the moment it was last seen, so SQL Logger was saving about 16,000 rows a day for them. The plugin now tells SQL Logger to skip those. Presence, device counts, channel use, CPU and signal are kept exactly as before, anything you had already told SQL Logger to skip is kept, and existing history is untouched.

## 0.7.3 — 23 September 2026

The controller's history is one row per check, not up to six. Each check updated the controller's readings one at a time, and SQL Logger saved a separate row for each one that had changed. The readings now go in together. The plugin also tells SQL Logger to skip the three lists the controller keeps as text — the Wi-Fi generation mix, the worst clients and the nearby networks — which change at most checks and cannot be charted. Every number is kept exactly as before.

## 0.7.2 — 11 September 2026

The plugin carries a note of where its code lives on GitHub, the same way other Indigo plugins do. Nothing else changed.

## 0.7.1 — 7 September 2026

The help text in the settings dialog was cut off mid-sentence, because the dialog was stretched wider than its own window. The two long pieces of help now sit where they wrap properly. No setting or behaviour changed.

## 0.7.0 — 29 August 2026

- **Access point models have their proper names.** UniFi's short model codes can mislead — its code for the UAP-AC-Lite is U7LT, which has nothing to do with Wi-Fi 7 — so **Model** now shows the name, such as **UAP-AC-Lite** or **U6-LR**, and a new **Model code** state keeps UniFi's code. A code the plugin does not know is shown as it is.
- **New Preview Minimum RSSI and Apply Minimum RSSI menu items.** The preview lists every device a minimum signal level would cut off, and changes nothing. Apply reads each change back, so a change the controller ignores is reported as a failure rather than a success.

## 0.6.4 — 2 August 2026

The **About** item in the Plugins menu opens this project's page. It went nowhere before.

## 0.6.3 — 21 July 2026

Log lines no longer come out with the time printed twice, and a log line with a mistake in it keeps its details rather than losing them.

## 0.6.2 — 14 July 2026

One failed check no longer stops the plugin. A controller that was slow to answer could stop the plugin's checking, leaving a gap until Indigo restarted it. Now a failed check gives one warning and the next check carries on, further failures stay out of the log, and the log says how many checks were missed once the controller answers again.

## 0.6.1 — 14 July 2026

New **Geofence Switch** device, a plain on and off switch for Apple Home to turn on and off as a phone arrives and leaves. It is listed first when you choose a UniFi WiFi Client's geofence switch.

## 0.6.0 — 14 July 2026

A UniFi WiFi Client device can be paired with a **geofence switch** that the phone's own location turns on and off. Home when either Wi-Fi or the switch says home, and away the moment the switch says the phone has left and it is off your Wi-Fi, with no ten-minute wait. The plugin acts on the switch as soon as it changes, and a new **Presence Source** state shows what decided each verdict.

## 0.5.1 — 29 June 2026

An access point is only marked offline once it has been away from the controller for the new **AP offline grace** time, three minutes to start with, so the restarts of a firmware update no longer set off alarms. While it is away for less than that, its summary shows what the controller says it is doing, such as **Upgrading**.

## 0.5.0 — 29 June 2026

The plugin shows much more of what the controller already knows.

- On the controller: internet status, delay and dropouts, the gateway's speed test result and how old it is, your public internet address, the gateway's CPU and memory, wired and wireless device counts, the mix of Wi-Fi generations, a count of devices on the oldest Wi-Fi standards, the least satisfied devices, how many access points need a firmware update, and how many neighbouring networks can be heard on each 2.4 GHz channel.
- On each access point: firmware version and whether an update is waiting, CPU, memory and load, the speed of its network cable against what it could manage, the switch and port it is plugged into, how much data it is passing, and how many neighbouring networks share its 2.4 GHz channel.
- **Controller Version** is filled in. It was always empty before.

## 0.4.1 — 29 June 2026

An access point that the controller still lists but which is not connected now shows as offline, with the reason where the controller gives one. Before, it showed as online.

## 0.4.0 — 29 June 2026

- A UniFi console with its own Wi-Fi, such as a Dream Router or Dream Machine, is found and shown as an access point.
- An access point you remove from UniFi has its Indigo device removed too, after three checks, unless a trigger, schedule, action group or control page still uses it. A new **Auto-remove AP devices** setting turns this off.

## 0.3.0 — 11 June 2026

UniFi WiFi Client devices gain **Presence** — home the moment the device connects, away only after it has been gone for the new **Presence: away after (minutes)** setting — with new **A Tracked Client Arrived** and **A Tracked Client Left** triggers. The time a device was last seen is kept through a restart of the plugin.

## 0.2.2 — 10 June 2026

A tidy-up of the code with no change you would notice.

## 0.2.1 — 5 June 2026

**Send Status Request** works on access point and client devices. It used to do nothing but write an error to the log. A blank or mistyped number in the settings no longer stops the plugin starting.

## 0.2.0 — 31 May 2026

Each access point lists the Wi-Fi devices connected to it, with their band, signal and satisfaction, for use on a dashboard.

## 0.1.1 — 30 May 2026

An access point that is online shows green whatever the settings check found, and each access point device keeps its name in step with the name in UniFi.

## 0.1.0 — 30 May 2026

First release.
