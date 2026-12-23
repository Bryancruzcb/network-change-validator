# Two captures of a Cisco always-on sandbox

These are the steps for one run, written for a person who is not a network engineer. The run reads a
network device that Cisco keeps on for anyone to try, saves what it read twice, two minutes apart, and
compares the two. It changes nothing on the device.

The always-on run has not run. Its scripts were tried on made-up devices only, so expect the first try
to find something. A run that stops early is a result too, and it keeps what is needed to see why.

It is worth doing for two reasons. `ncv` has never read a device that runs NX-OS, the system of
Cisco's data center switches. And every published capture so far comes from one lab.

## Before you start

- **You need a free Cisco.com account** and this project set up in WSL, as for the other lab runs.
- **Cisco allows one reservation at a time, over all its sandboxes, and an always-on sandbox counts as
  one.** So the reservation of the Modeling Labs lab has to be over first. End it only when you are
  finished with that lab: a new reservation starts with an empty one.
- **Close the lab's VPN.** An always-on sandbox needs none, and while the lab's VPN is open its name
  server does not answer.
- **Other people use the same device while you do.** Only read. Do not type commands into it
  yourself, and never `configure`: a change there changes it for all of them.

## Step 1. Find the sandbox

1. Open <https://developer.cisco.com/sandbox/search> and sign in.
2. Type `Nexus` into the search box, then try `NX-OS`.
3. Look at the label on each card. You want a card for a Nexus 9000 that says **Always on**. A card that
   says **On demand** is another kind: leave it.

What you may see, and what to do:

| What you see | What to do |
|---|---|
| A Nexus card that says **Always on** | Go to step 2 |
| That card also says **Maintenance** or **At capacity** | It cannot be started now. Try again another day |
| No Nexus card that says **Always on** | NX-OS has to wait. Write down the date and what you searched for. Then do the same steps with an IOS XE sandbox, below |
| No cards at all, or a notice that the sandboxes are closed | Stop here, and write down what the notice says and its date |

**With no NX-OS sandbox, use an IOS XE one.** Search for `Catalyst`, and take a card that says **Always
on**. Try the Catalyst 9000 first: it is a switch, and `ncv` has read no Cisco switch. If there is
none, take the Catalyst 8000. Two things do not help with NX-OS: the Modeling Labs sandbox, whose
NX-OS device never started when it was tried on 2026-11-21, and an **On demand** Nexus card, which
needs a VPN of its own that these steps do not cover. If you see such a card, note its name and ask
before you reserve it.

## Step 2. Start it and find four things

1. Open the card's **Details** and read its **Instructions**: how long a session lasts, and any rules
   for its use. The run needs about ten minutes.
2. Press **Launch**. If the page says you already have a reservation, end that one first (see
   "When you are done"). One that failed counts too.
3. Open the **Reservations** page and wait until the **Open sandbox** button can be pressed. That takes
   a few minutes.
4. Press **Open sandbox**. Leave that page open. Find on it:
   - under **Instructions**, the device's **address** and its **SSH port**. The port is often 22. If
     several ports are listed, take the one for SSH, and not NETCONF, RESTCONF, or HTTPS;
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

Then it works alone, for about eight minutes. That is an estimate. Lines that start with `==` say which
of its seven steps it is at. To stop it, press Ctrl-C.

## Step 4. Read how it ended

Right after it ends, type `echo $?`. The number says how it went:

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
  `-o KexAlgorithms=+` and the word it offers.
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
   and the name of the log: `output/lab/always-on-nxos-<date>-<time>.log`. Do not send the password, and
   do not paste the captures.

The files stay on this computer, in two folders git ignores:

| Where | What it is |
|---|---|
| `captures/always-on-<os>-<stamp>/` | the two captures, `first` and `second`, and `intent.yaml`, the checklist written from the first. **Not masked**: the captures hold the device's whole configuration |
| `output/lab/always-on-<os>-<stamp>.log` | what the run printed |
| `output/lab/always-on-<os>-<stamp>-raw/` | each command and the device's raw answer, masked |
| `output/lab/always-on-<os>-<stamp>-unicon/` | what the device showed at each login, masked |
| `output/lab/always-on-<os>-<stamp>-repeat/` | the report of first against second |

## Before anything is published

Nothing from this run goes into the repository before a person has read every line of it. The device is
shared, so its configuration can name other people: a user name, a mail address in a comment, a
description, a banner. `sanitize_capture.py` takes out passwords, keys, and a few places where names
stand. It cannot know a name when it sees one.

1. Make the copy: `.venv/bin/python scripts/lab/sanitize_capture.py captures/always-on-nxos-<stamp> <new folder>`.
2. Read every line of each `config.json` in it, and the other files too.
3. If anyone is named, that capture's configuration is not published.
4. Write down in the run's `SOURCE.md` what was removed, and that the sandbox was a shared one.

"Publishing a run" in [scripts/lab](../scripts/lab/README.md) has the rest. It was written for the
Modeling Labs runs, which have one change and a prediction. This run has neither: nobody here changed
anything, and what differs between its captures is recorded and not judged.

## What this rests on

Read on 2026-12-22:

- Cisco's own pages: [getting started](https://developer.cisco.com/docs/sandbox/getting-started/),
  [reserving](https://developer.cisco.com/docs/sandbox/reservation/),
  [connecting](https://developer.cisco.com/docs/sandbox/connection/), and the
  [questions and answers](https://developer.cisco.com/docs/sandbox/faqs/). The labels and buttons above,
  the rule of one reservation, and "no VPN" are theirs. They name one always-on sandbox, an IOS XR one.
- The catalog itself loads its cards by script and could not be read without a browser and an account. So
  whether it holds an NX-OS or an IOS XE sandbox today is not known here.
- Cisco's community forum refused to be read, so this is from search summaries of its posts. There were
  always-on sandboxes for a Nexus 9000, a Catalyst 8000, and a Catalyst 9000 in 2026, each reported
  down and back at some time. This year a Cisco answer said of the Nexus one that it was back and not
  planned to go. Cisco is also moving the sandboxes to a new platform and announced a closure for it
  whose dates changed more than once. A notice on the page is more recent than this.
