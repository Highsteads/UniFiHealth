---
title: Settings
nav_order: 6
---

# Settings

## The plugin's settings

Open these with **Plugins → UniFi Health → Configure**. They apply to everything the plugin does. The controller's address and sign-in details are not here — they go in the controller device or in a settings file, both explained below.

| Setting | What it does |
|---|---|
| **Update frequency (seconds)** | How often the plugin checks the controller. It starts at 60, and takes 30 to 3600. |
| **Utilisation warning threshold (%)** | How busy a 2.4 GHz channel can get before the settings check reports it, and how busy any band can get, on average over 15 minutes, before the Event Log says so and the **An AP Band Went Over the Utilisation Threshold** trigger runs. It starts at 70, and takes 0 to 100. |
| **Satisfaction warning threshold** | The satisfaction score below which a UniFi WiFi Client device runs the **A Client Is Below the Satisfaction Threshold (runs at every check)** trigger. It starts at 80, and takes 0 to 100. |
| **Presence: away after (minutes)** | How long a device you follow must be off your network before it counts as away. It starts at 10, and takes 2 to 1440. Arriving home always counts at once. Without a geofence switch, a device also has to be missing from two checks in a row. |
| **Auto-create AP devices** | Ticked, the plugin creates a device for every access point it finds, including a console with its own Wi-Fi such as a Dream Router. It is ticked to start with. |
| **Auto-create gateway devices** | New in 0.14.0. Ticked, the plugin creates a read-only device for every UniFi gateway it finds, including a console that is the router. It is ticked to start with. |
| **Auto-remove AP and switch devices** | Ticked, the plugin deletes an access point's or a switch's device once you remove it from UniFi and it has been missing from three checks in a row, and for at least half an hour, unless a trigger, schedule, action group or control page still uses it. It is ticked to start with. [How it works](how-it-works.md) explains the safeguards. |
| **Auto-create switch devices** | New in 0.12.0. Ticked, the plugin creates a device for every UniFi switch it finds. It is ticked to start with. **Discover / Create AP and Switch Devices** makes them whatever this says. Port devices are never made by themselves. |
| **AP offline grace (minutes)** | How long an access point must be away from the controller before its device goes off. It starts at 3, which rides out the restarts of a firmware update, and takes 0 to 1440. Set it to 0 to mark an access point offline at once. The same time applies to switches. |
| **Pushover WiFi alerts** | Ticked, the plugin sends a Pushover message when an access point restarts or the controller device becomes **Unreachable** or **Sign-in refused**. You need the Pushover plugin installed and turned on. It is unticked to start with. |
| **Listen for controller events** | Ticked, the plugin keeps one connection open to the controller's live event stream and hears restarts, roams, joins and alerts as they happen. It only listens, and the regular checks carry on as before. It is ticked to start with, and unticking it takes effect within a second or two of **Save**. Built from the documents, not yet proven. See [Live events](event-stream.md). |
| **Never change the network** | New in 0.14.0. Ticked, UniFi Health only watches: Restart, Locate, the light, Disable and Enable, Block, Unblock, Reconnect, both PoE power cycles, transmit power and Apply Minimum RSSI are all refused before anything is sent, and the Event Log says so. The plugin checks it at the moment each change would be sent, inside the one place the plugin sends changes, so nothing can slip past. It is unticked to start with, and takes effect when you click **Save**. |
| **Log level** | How much the plugin writes to the Event Log. **Info**, to start with, shows what changes. **Debug** adds every step, which helps when asking for help. **Warning** and **Error** keep the log to problems only. |

The dialog will not save a number setting that is not a whole number in its range, and marks the one to put right. A change takes effect as soon as you click **Save**.

### Keeping the controller's details in one file

You can keep the controller's address and sign-in details in a shared file instead of typing them into Indigo. The file is called `IndigoSecrets.py` and lives in `/Library/Application Support/Perceptive Automation/`. If you run other plugins of mine you may have one already — add these lines to it. If not, create a plain text file with that name holding them:

```python
UNIFI_HOST     = "192.168.1.1"
UNIFI_USERNAME = "your-local-unifi-user"
UNIFI_PASSWORD = "your-password"
```

From 0.12.0 you can instead give an API key, made in UniFi under the Integrations settings:

```python
UNIFI_API_KEY = "your-api-key"
```

The plugin tries the key first. If the controller will not take it for the plugin's requests, which is possible because UniFi's API keys are meant for its documented interface and this has not been proven, the plugin signs in with the username and password when it has them, and says which one it used in the Event Log. With a key and no password, a controller that refuses the key shows **Sign-in refused**. This is built from the documents, not yet proven.

Change the values to your own. The plugin comes with `IndigoSecrets_example.py`, inside the plugin, which lists every name it reads. If you use Pushover and want the messages to go to a particular Pushover user, add that user's key too:

```python
PUSHOVER_USER_TOKEN = "your-pushover-user-key"
```

When the file has a value, it is used, whatever the controller device says. With the controller's address, and a username and password or an API key, in the file, the plugin creates the controller device by itself when it starts and finds none. After changing the file, choose **Plugins → UniFi Health → Reload** so the plugin reads it again.

## The controller device's settings

Open these by double-clicking the **UniFi Controller** device.

| Setting | What it does |
|---|---|
| **Controller IP / Hostname** | The controller's network address, such as `192.168.1.1`, or its name. Leave it blank if the settings file has it. |
| **Port** | 443 for a UniFi console such as a Dream Machine or Dream Router, which is how it starts. For the UniFi Network application on a computer, or an older Cloud Key, use the port you reach it on, usually 8443. A console reached on another port works too. It must be a whole number from 1 to 65535, or blank for 443. |
| **Username** and **Password** | The local account the plugin signs in with. Leave them blank if the settings file has them. |
| **API key (optional)** | New in 0.12.0. A UniFi OS API key, tried before the username and password. The settings file's `UNIFI_API_KEY` wins over this box. |
| **Site** | New in 0.14.0. The short name of the UniFi site, as UniFi Network shows it in its web address (`/manage/default/...`). Almost every controller has one site, called **default**, which is how it starts. Every request the plugin makes uses it. Letters, digits, `-` and `_` only. **Built from the documents, not yet proven**: this house has one site, so a second has not been tried. |
| **Verify SSL** | Leave this unticked unless your controller has a proper security certificate. Most home controllers use one they made themselves, and with this ticked the plugin would refuse to connect to it. It is unticked to start with. A change takes effect when you click **Save**. |
| **Save without configuring** | Tick this to save the device before you have the sign-in details. It shows **Not configured** and stays idle until you add them. |

The dialog will not save until it has an address, and a username and password or an API key, from these boxes or the settings file, unless **Save without configuring** is ticked.

## A switch or port device's settings

The plugin fills in a switch or gateway device itself. For a **UniFi Switch Port** device, pick the **UniFi Controller**, the **Switch or gateway** and the **Port** from the lists, which fill in once the controller has connected. The dialog will not save a switch or a port that already has a device, and says which device has it. If you change the switch or port of an existing port device, its link starts again as **unknown**, so the change itself runs no link trigger.

## An access point device's settings

You rarely need these, because the plugin fills them in when it creates the device.

| Setting | What it does |
|---|---|
| **UniFi Controller** | The controller the access point belongs to. |
| **Access Point** | The access point, chosen from those the controller has. The list fills in once the controller has connected. |

## A UniFi WiFi Client device's settings

| Setting | What it does |
|---|---|
| **UniFi Controller** | The controller the device connects through. |
| **Client** | The device to follow, chosen from those connected to your network at that moment. Once one UniFi WiFi Client device exists and a check has run, the list also shows the devices the controller has blocked, marked **(blocked)**. |
| **Geofence switch (optional)** | An on and off switch the phone's own location turns on when it arrives home and off when it leaves. Leave it at none to use Wi-Fi alone. [How it works](how-it-works.md) explains how to set one up. |

## Geofence Switch

It has no settings.
