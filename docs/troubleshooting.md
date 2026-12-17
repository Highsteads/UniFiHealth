---
title: When something goes wrong
nav_order: 8
---

# When something goes wrong

Each section starts with what you see, then what it means and what to do.

## No controller device appears

The plugin only creates the controller device by itself when the settings file holds the controller's address and either a username and password or an API key. The Event Log says **There is no UniFi Controller device yet** when it starts without them.

- Either add the lines to `IndigoSecrets.py`, as [Settings](settings.md) shows, and choose **Plugins → UniFi Health → Reload**,
- or create the device yourself with **New Device → UniFi Health → UniFi Controller**.

## The controller device will not save

The dialog needs an address, and a username and password or an API key, from its own boxes or the settings file. It also refuses a port that is not a whole number from 1 to 65535, and an address it cannot use. Fill in the boxes it marks, or tick **Save without configuring** to save it and come back later.

## The controller shows "Not configured"

The device was saved without its address or sign-in details, with **Save without configuring** ticked. It is left alone until you open it and fill them in, or add them to `IndigoSecrets.py` and choose **Plugins → UniFi Health → Reload**. The Event Log says once what it needs.

## The controller shows "Unreachable"

The plugin cannot sign in to the controller, or the controller has not answered three checks in a row. The Event Log has a warning at each check that says why.

- **"the controller could not be reached at ..."** — nothing answered at that address and port. Check the address in **Controller IP / Hostname** or the settings file, and check **Port** — 443 for a UniFi console, usually 8443 for the UniFi Network application on a computer or an older Cloud Key.
- **"the controller answered ... to the sign-in"** or **"did not answer the sign-in"** — the controller answered the sign-in with an error of its own, or not at all. Try again later, and restart the controller if it goes on.
- **"the controller said it could not give ..."** or **"... held no list"** — the controller answered, but with an error inside the answer or without the list asked for. This happens for a while after a UniFi Network update, or when the account has no rights to the site. The plugin counts it as a check with no answer, and never as a network with no devices, so nothing is deleted.
- **"no controller address is set"** or **"no credentials are set"** — the plugin has no address, or no username and password or API key, to use. Fill them in on the controller device or in the settings file.

If you have just changed `IndigoSecrets.py`, choose **Plugins → UniFi Health → Reload** so the plugin reads it again.

## The controller shows "Sign-in refused"

The controller answered and turned the sign-in away. The Event Log says which of these happened.

- **"the username or password is wrong"** — check both, on the controller device or in `IndigoSecrets.py`. Check the account is a local account on the controller, not a Ubiquiti cloud account, and does not use two-step verification. A replaced or reset console has a new password.
- **"the controller did not accept the API key"** (0.12.0) — the key is wrong or deleted, or the controller does not take API keys for the plugin's requests, which has not been proven. Add `UNIFI_USERNAME` and `UNIFI_PASSWORD` as well and the plugin signs in with those instead.
- **"refusing sign-ins for now, because of too many wrong ones"** — the console has locked the account for a while. Correct the password if it was wrong, then wait a few minutes.
- **"wants a second sign-in step (two-step verification)"** — the account uses two-step verification, which the plugin cannot answer. Make a local account without it, or use an API key. This one is built from the documents, not yet proven.

The plugin waits before each new try: 5 minutes, then 10, 20, 40, and at most 60. While it waits, the actions, the minimum RSSI menu items and **Test Connection** send nothing and say so in the Event Log. Once the username and password are right, choose **Plugins → UniFi Health → Reload** and it tries at once.

## The log says "no answer from the controller"

Two checks in a row got no answer within 45 seconds: the controller was slow or had gone away for a moment. One missed check on its own is not logged. The plugin tries again at the next check, and the devices keep what they last showed. When it answers again, the log says so and how many checks were missed. If three checks in a row fail, the controller shows **Unreachable** and the section above applies.

## No access point devices appear

- Check the controller device shows **Connected** first.
- Check **Auto-create AP devices** is ticked in **Plugins → UniFi Health → Configure**, or choose **Plugins → UniFi Health → Discover / Create AP and Switch Devices**.
- Access points and switches are made into devices. A gateway without Wi-Fi gets none, and switch ports get one only when you choose **Plugins → UniFi Health → Add Port Devices for a Switch...** or make one yourself.

## No switch devices appear

- Check the controller device shows **Connected** first.
- Check **Auto-create switch devices** is ticked in **Plugins → UniFi Health → Configure**, or choose **Plugins → UniFi Health → Discover / Create AP and Switch Devices**, which makes them whatever that setting says.
- A UniFi gateway, even one with switch ports, is not a switch and gets no switch device. Its ports can still have port devices.

## An action says it "may have" been carried out

The plugin sent it, but the controller's reply was lost on the way back, so it cannot know whether the controller acted. It does not send it again, because a restart or a power cycle sent twice is worse than a minute's doubt. The next check shows what happened: an access point's uptime starting again, a client's blocked state, or a port's power. Run the action again only if that shows nothing changed.

## An action says it was not sent because it was asked too recently

Each action has a wait, so a trigger that fires over and over cannot keep hitting the same thing: ten minutes between restarts of one access point, five minutes between transmit power changes on one band, a minute between client commands for one device, and five minutes (and four a day) for a PoE port. The Event Log says how long to wait.

## Restart Access Point says the access point is also the router

A console with its own Wi-Fi, such as a Dream Router or Dream Machine, has an access point device too. Restarting it would restart the router, the controller and your internet connection, so the plugin refuses. Restart it from the UniFi app if you really mean to.

## An access point shows "Upgrading..." or another word with dots after it

The access point is not connected to the controller at the moment, and the word is what the controller says it is doing. The device stays on while this lasts up to the **AP offline grace** time, three minutes to start with, because firmware updates and restarts cause short gaps. If it lasts longer, the device goes off and shows **Offline**.

## An access point shows "Removed from controller (still referenced)"

You have removed this access point from UniFi, but a trigger, schedule, action group or control page still uses its Indigo device, so the plugin has not deleted it. The Event Log names what uses it. Change those to use another device, then delete this one yourself.

## I renamed an access point in Indigo and the name changed back

The plugin keeps each access point's name in step with its name in UniFi. Rename it in UniFi instead, and the Indigo device follows at the next check.

## The Audit Flags say "2.4GHz min-RSSI off" on every access point

Turn on the minimum signal level for 2.4 GHz on each access point, in the UniFi app or with **Apply Minimum RSSI**. On UniFi Network 10 and later the plugin does not check this, because there is no such setting. If the flag still shows there, check **Controller Version** on the controller device has a version in it.

## Apply Minimum RSSI says the controller has no minimum RSSI on each access point

Your controller runs UniFi Network 10 or later, which moved this setting off the access points. The plugin sends nothing. [The plugin menu](plugin-menu.md) explains.

## A phone I want to follow is not in the Client list

The list shows devices connected to your network at that moment, and, once you have one UniFi WiFi Client device and a check has run, the devices the controller has blocked, marked **(blocked)**. Wake the phone, make sure it is on your Wi-Fi, then open the dialog again.

## The controller's Event Stream State says "not supported" or stays on "reconnecting"

Nothing is lost: the regular checks carry on and every device and older trigger works as before. **not supported** means the controller refused the live event stream, and the Event Log says why once. If the controller device signs in with an API key, the stream may need a username and password instead, with the API key left blank. **reconnecting** for more than ten minutes while the controller shows **Connected** gets one warning in the Event Log. Choose **Plugins → UniFi Health → Show Event Stream Status** and include what it writes if you ask for help. The stream is **built from the documents, not yet proven**, so a report either way is welcome. See [Live events](event-stream.md).

## A Live Event trigger never runs

Check that the controller device's **Event Stream State** is **connected**, then choose **Show Event Stream Status** and look at **Events by name**. If the event you are waiting for is not listed, the controller has not sent it. Which events a controller sends differs from one version of UniFi Network to another, and one project that reads this stream says sign-ins are never sent, so some of these triggers may never run on your controller. The older triggers on the [Actions and triggers](actions-and-triggers.md) page do not depend on the stream.

## A phone stays "away", or shows as a new device

An iPhone can show itself to each network with a made-up hardware address that changes from time to time. On the phone, open **Settings → Wi-Fi**, tap your home network, set **Private Wi-Fi Address** to **Off** or **Fixed**, and then choose the phone again in its UniFi WiFi Client device, because its address will have changed.

## A phone takes ten minutes to show "away"

That is the **Presence: away after (minutes)** setting at work. You can shorten it, down to two minutes, but phones drop off Wi-Fi to save battery, so a short setting will mark people away while they are at home. For a quick and reliable away, add a geofence switch, as [How it works](how-it-works.md) explains.

## Pushover messages do not arrive

- Check **Pushover WiFi alerts** is ticked in **Plugins → UniFi Health → Configure**.
- Check the Pushover plugin is installed and turned on. The Event Log says **Pushover plugin not available** if it is not.
- The plugin sends at most one message for the same access point, or for the controller, in any half hour.

## The log says "could not set the SQL Logger ignore list"

The plugin could not add its busiest states to SQL Logger's skip list for that device. Everything else works as normal, and SQL Logger simply keeps a history of those states as well.

## Still stuck?

Choose **Plugins → UniFi Health → Test Connection**, copy the lines it writes to the Event Log, and post them on the [Indigo forum](https://forums.indigodomo.com) with a description of what you see. You can also [raise an issue on GitHub](https://github.com/Highsteads/UniFiHealth/issues).
