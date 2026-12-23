# Two captures of a Cisco always-on sandbox

These are the steps for one run, written for a person who is not a network engineer. The run reads a
network device that Cisco keeps on for anyone to try, saves what it read twice, two minutes apart, and
compares the two. It changes nothing on the device.

It ran once, on 2026-12-23, on the IOS XE sandbox **Catalyst 9000v Always On**, and went through to its
end ([what was captured](../fixtures/always-on-2026-12-23/SOURCE.md)). "What the first run met", below, says
what these steps had wrong. The always-on run has not run on NX-OS, so there expect the first try to find
something. A run that stops early is a result too, and it keeps what is needed to see why.

NX-OS is what it is still worth doing for. It is the system of Cisco's data center switches, and `ncv` has
never read a device that runs it.

## Before you start

- **You need a free Cisco.com account** and this project set up in WSL, as for the other lab runs.
- **Cisco allows one reservation at a time, over all its sandboxes, and an always-on sandbox counts as
  one.** So the reservation of the Modeling Labs lab has to be over first. End it only when you are
  finished with that lab: a new reservation starts with an empty one.
- **Close the lab's VPN.** An always-on sandbox needs none, and while the lab's VPN is open its name
  server does not answer.
- **Other people use the same device while you do.** Only read. Do not type commands into it
  yourself, and never `configure`: a change there changes it for all of them. The sandboxes' own pages
  ask for no command that affects connectivity, and the NX-OS one for no change to configuration you
  did not make.

## Step 1. Find the sandbox

1. Open <https://developer.cisco.com/sandbox/search> and sign in.
2. On the left, under **Access type**, choose **Always on**. Eight cards were left when this was read
   on 2026-12-23.
3. Look for the card named **NX-OS Always On**. NX-OS is the system of Cisco's Nexus switches, but the
   card does not say "Nexus", so a search for that word does not find it. The cards named **Nexus
   Dashboard** are another product: leave them.

What you may see, and what to do:

| What you see | What to do |
|---|---|
| **NX-OS Always On**, and its card says neither **Under maintenance** nor **At capacity** | Go to step 2 |
| **NX-OS Always On** that says **Under maintenance** | It cannot be started now, whatever buttons the card shows. It said so on 2026-12-23. Look at this card again another day |
| A card that says **At capacity** | All its places are taken. Try again later |
| No card named **NX-OS Always On** | NX-OS has to wait. Write down the date |
| No cards at all, or a notice that the sandboxes are closed | Stop here, and write down what the notice says and its date |

**An IOS XE sandbox works the same way.** The card named **Catalyst 9000v Always On** is the one that was
read on 2026-12-23. The other is **Catalyst 8000v Always On**, a router. Neither was under maintenance that
day. Neither says anything about NX-OS. Two more things do not help with NX-OS: the Modeling
Labs sandbox, whose NX-OS device never started when it was tried on 2026-11-21, and a card that says
**On demand**, which is another kind. Most of those need a VPN of their own, which these steps do not
cover. If you see one for NX-OS, note its name and ask before you reserve it.

## Step 2. Start it and find four things

1. Open the card's **Details** and read its **Instructions**: its rules, and whether it asks for a
   VPN. Cisco's pages say an always-on sandbox is reached without one. If this one asks for one all
   the same, stop: these steps do not cover a VPN. The card's own page also shows the device's address,
   before anything is started. For the Catalyst 9000v it is under **Cat9000v Host**, on the line
   **Public URL**. Write it down.
2. Press **Launch**. On 2026-12-23 the two Catalyst pages said that this starts the sandbox now, for
   six hours. The run needs less than ten minutes, the questions included. **Reserve**, beside it, is for
   choosing another time and is not needed. If the page says you already have a reservation, end that one
   first (see "When you are done"). One that failed counts too.
3. Open the **Reservations** page and wait until the **Open sandbox** button can be pressed. That takes
   a few minutes.
4. Press **Open sandbox**. Leave that page open. Find on it:
   - under **Instructions**, the device's **address** and its **SSH port**. On the three cards named
     above, the address is the name on the line **Public URL**. It is a name such as
     `sandbox.example.com`, with no `https://` in front: the same name that the card's own page showed
     in point 1. The port is on the line **ssh port**, and was 22 on all three. Do not take the port for
     NETCONF, RESTCONF, gNMI, or HTTPS;
   - under **Access Details**, the **user name** and the **password**. They are made for this
     reservation and stop working when it ends. The mail with the subject "[Active] Access your sandbox
     now" holds the same.

## Step 3. Run it

Open the **Ubuntu** terminal from the Start menu. A terminal inside another program can lose a pasted
password. Type these lines, one at a time. For NX-OS:

```bash
cd ~/network-change-validator
git pull
bash scripts/lab/run-always-on.sh nxos
```

For an IOS XE sandbox the last line is:

```bash
bash scripts/lab/run-always-on.sh iosxe
```

It asks four questions. Copy each answer from the page:

| Question | What to give |
|---|---|
| `Sandbox address` | the address alone, as in `sandbox.example.com`. No `https://`, no user name, no port |
| `SSH port` | the number. Press Enter for 22 |
| `Sandbox user name` | the user name from **Access Details** |
| `Sandbox password` | the password from **Access Details**. Nothing shows while you type or paste it. Press Enter after it |

Then it works alone. On 2026-12-23 that took three and a half minutes, two of them a wait. Lines that start
with `==` say which of its seven steps it is at. To stop it, press Ctrl-C.

A line `ncv cannot capture it` for some of the four features does not stop the run, which goes on without
them. The line gives the reason: the device does not run that feature, or `ncv` could not read its answer.
On 2026-12-23 those were OSPF and BGP, and the switch runs neither.

## Step 4. Read how it ended

Right after it ends, type `echo $?`. The number says how it went. If you missed it, look in the
log, which "When you are done" names: a line with `done: captures in` means 0, and a run that ended any
other way has no such line.

| Number | What it means | What to do |
|---|---|---|
| 0 | It ran to the end. Both captures were made, and the last lines say what differed between them. A difference is not a fault: somebody else may have changed the device | Go to "When you are done" |
| 1 | It stopped early. The line that starts with `==` above the end says at which step | See the list below |
| 2 | It could not start: an answer or a file was not usable. Its last line says which | Correct that and run it again |
| 4 | Nothing answered at that address and port. No login was sent | Compare both with **Instructions**. Close the lab's VPN. Try another network, such as a phone's hotspot: some networks block these ports |

After a 1, the line above says which of these it was:

- **`could not connect`**. The login or the connection failed. Run it once more and copy the password
  again. If it fails again, read what the device showed at the login. The last line names the folder it
  is in, which ends in `-unicon`: type `cat`, a space, that folder's name, and `/*`. Your login is hidden
  in it. A line there such as `no matching host key type found. Their offer: ssh-rsa` means that the
  device is older than your `ssh` accepts. Then do this, with the option and the word that the line
  names:

  ```bash
  cp testbeds/always-on-nxos.yaml testbeds/lab-always-on.yaml
  sed -i 's/ssh_options: /ssh_options: -o HostKeyAlgorithms=+ssh-rsa /' testbeds/lab-always-on.yaml
  NCV_TESTBED=testbeds/lab-always-on.yaml bash scripts/lab/run-always-on.sh nxos
  ```

  When the line says `no matching key exchange method found`, the option is
  `-o KexAlgorithms=+` and the word it offers. For an IOS XE sandbox, write `iosxe` where the first
  and the last of the three lines say `nxos`.
- **`running config: not read`**. This login may not read the device's configuration. Then `ncv` cannot
  capture this device at all, and that is the result. Do not look for a way around it.
- **`ncv cannot capture it`** for every feature. The device answered in a form `ncv` does not know. What
  it said is kept in the folder that ends in `-raw`, and that is what a fix needs.
- **Anything else.** Run it once more. If it stops at the same place, leave it there. What it kept is
  enough to work from.

## When you are done

1. **End the reservation**: on the **Reservations** page, press **End reservation**. Only then can you
   start another, an IOS XE one after the NX-OS one for example.
2. **Tell the person or the assistant who works on this project** that it ran, the number from step 4,
   and the name of the log: `output/lab/always-on-<os>-<date>-<time>.log`, where `<os>` is `nxos` or
   `iosxe`. Do not send the password, and do not paste the captures.

The files stay on this computer, in two folders git ignores. `<stamp>` is the date and time of the run:

| Where | What it is |
|---|---|
| `captures/always-on-<os>-<stamp>/` | the two captures, `first` and `second`, and `intent.yaml`, the checklist written from the first. **Not masked**: the captures hold the device's whole configuration |
| `output/lab/always-on-<os>-<stamp>.log` | what the run printed |
| `output/lab/always-on-<os>-<stamp>-raw/` | each command and the device's raw answer, masked |
| `output/lab/always-on-<os>-<stamp>-unicon/` | what the device showed at each login, masked |
| `output/lab/always-on-<os>-<stamp>-baseline/` | the report of first against itself |
| `output/lab/always-on-<os>-<stamp>-repeat/` | the report of first against second |

## Before anything is published

Nothing from this run goes into the repository before a person has read every line of it. The device is
shared, so its configuration can name other people: a user name, a mail address in a comment, a
description, a banner. `sanitize_capture.py` takes out passwords, keys, and a few places where names
stand. It cannot know a name when it sees one.

1. Make the copy: `.venv/bin/python scripts/lab/sanitize_capture.py captures/always-on-<os>-<stamp> <new folder>`.
2. Read every line of each `config.json` in it, and the other files too.
3. If anyone is named, that capture's configuration is not published.
4. The script keeps addresses. Take out by hand the ones that are inside somebody's own network and that
   nothing needs. On 2026-12-23 those were the TACACS+ server's and the NTP server's.
5. Write down in the run's `SOURCE.md` what was removed, by the script and by hand, and that the sandbox was a
   shared one.

"Publishing a run" in [scripts/lab](../scripts/lab/README.md) has the rest. It was written for the
Modeling Labs runs, which have one change and a prediction. This run has neither: nobody here changed
anything, and what differs between its captures is recorded and not judged.

## What the first run met

On 2026-12-23, from 10:26 to 10:30 PT, on **Catalyst 9000v Always On**:

- The address was hard to find on the page. Step 2 now says where the card's own page has it.
- The run was shorter than these steps said: three and a half minutes, not eight.
- Two of the four features could not be captured, because the switch runs neither OSPF nor BGP. These steps
  had not said that the run goes on without them.
- Nobody wrote down the exit number. Step 4 now says how the log shows it.
- The table in "When you are done" left out the folder that ends in `-baseline`.
- The login could read the running configuration, and `ssh` needed no other option.
- Two addresses of servers in Cisco's own network were in the configuration, and the sanitizer keeps addresses.

## What this rests on

- Cisco's own pages, read on 2026-12-22 and again the day after:
  [getting started](https://developer.cisco.com/docs/sandbox/getting-started/),
  [reserving](https://developer.cisco.com/docs/sandbox/reservation/),
  [connecting](https://developer.cisco.com/docs/sandbox/connection/), and the
  [questions and answers](https://developer.cisco.com/docs/sandbox/faqs/). The labels and buttons above,
  the rule of one reservation, and "no VPN" are theirs.
- The catalog, read in a browser on 2026-12-23 without signing in. It listed eight always-on
  sandboxes. **NX-OS Always On** said **Under maintenance**: down for scheduled maintenance, with no
  date for its return. **Catalyst 9000v Always On**, whose page names IOS XE 17.15.01, and **Catalyst
  8000v Always On**, whose page names IOS XE 17.12.02, were not under maintenance, and their pages
  showed free places. Each of the three pages gives a public host name and SSH port 22, and says that
  the login is made anew for each reservation, that the device is shared, and that each user has full
  admin rights on it. Nothing was launched in that reading. Read again at about 10:20 PT that day, before the
  run, the NX-OS card still said **Under maintenance**.
- One run, of the Catalyst 9000v. Its login could read the device's configuration. Whether the NX-OS one's may
  is not known here. Full admin rights make it likely. Step 2 of the run says so when it may not.
- Cisco's community forum refused to be read, so this is from search summaries of its posts: in 2026
  Cisco was moving the sandboxes to a new platform, and gave dates for it that changed. A notice on
  the catalog is more recent than anything written here.
