# Example change folder (synthetic)

Made by hand, not captured from a device. It shows the layout the change-check workflow reads,
and it passes.

The change: r1 starts sending its logs to 192.0.2.10.

- `intent.yaml` is `intents/demo.yaml` with its own id and comment. It requires the log server line
  on r1.
- `pre/` is `fixtures/pre` without that line.
- `post/` is `fixtures/pre` as it is, with the line.

See [docs/CHANGE-CHECK.md](../../docs/CHANGE-CHECK.md).
