# CLI Tree

ChatStyle renders `chatclash --tree` from the registered Click command object; `chatclash --tree-brief` preserves the same nodes without parameter signatures. This page lists implemented, reachable commands only; planned capabilities must not appear as successful CLI leaves.

```text
chatclash
├── --help  # Show this message and exit.
├── --version  # Show the version and exit.
├── --tree  # Print the registered CLI tree and exit.
├── --tree-brief  # Print the registered CLI tree without parameter signatures and exit.
├── --interactive  # Auto prompt on missing args, -i forces interactive, -I disables it.
├── init [--home HOME] [--dry-run] [--local-only] [--url-env URL-ENV] [--subscription-url SUBSCRIPTION-URL] [--proxy-auth-env PROXY-AUTH-ENV] [--proxy-auth PROXY-AUTH] [--subconverter-url SUBCONVERTER-URL] [--yes] [--interactive]  # Initialize this machine and collect required ChatEnv config.
├── mihomo [--interactive]  # Install and manage the local runtime.
│   ├── install [--repo REPO] [--version VERSION] [--dry-run] [--force] [--daemon] [--interactive]  # Install the local Mihomo binary.
│   ├── logs [--tail TAIL] [--dry-run] [--interactive]  # Show local Mihomo runtime logs.
│   ├── reload [--dry-run] [--interactive]  # Hot-reload the current active config through Mihomo's controller.
│   ├── restart [--dry-run] [--interactive]  # Restart the local Mihomo runtime.
│   ├── start [--dry-run] [--interactive]  # Start the local Mihomo runtime.
│   ├── status [--interactive]  # Show local Mihomo runtime status.
│   ├── stop [--dry-run] [--interactive]  # Stop the local Mihomo runtime.
│   ├── uninstall [--dry-run] [--daemon] [--interactive]  # Uninstall the local Mihomo binary.
│   └── update [--repo REPO] [--version VERSION] [--dry-run] [--interactive]  # Update the local Mihomo binary.
├── provider [--env-profile PROFILE] [--base-url BASE-URL] [--timeout TIMEOUT] [--interactive]  # Log in to an SSPanel provider and manage its account session.
│   ├── account [--json] [--interactive]  # Read membership, balance and traffic quota summaries.
│   ├── checkin [--json] [--interactive]  # Check in once; an explicit already-checked-in result also succeeds.
│   ├── login [--credentials-file CREDENTIALS-FILE] [--email-env EMAIL-ENV] [--password-env PASSWORD-ENV] [--otp-env OTP-ENV] [--no-save] [--json] [--interactive]  # Establish a fresh session using account credentials.
│   ├── logout [--json] [--interactive]  # Remove the selected local session; leave its credentials configured.
│   ├── status [--json] [--interactive]  # Verify the selected account's saved session online.
│   └── subscription [--json] [--interactive]  # Check XMRth subscription link availability without printing or fetching links.
├── proxy [--interactive]  # Show and update local proxy endpoint settings.
│   ├── env [--no-mask] [--shell SHELL-NAME] [--persist] [--restore] [--dry-run] [--interactive]  # Print shell proxy environment exports.
│   ├── set [--http-port HTTP-PORT-VALUE] [--socks-port SOCKS-PORT-VALUE] [--controller-port CONTROLLER-PORT-VALUE] [--bind-host BIND-HOST] [--proxy-host PROXY-HOST-VALUE] [--dry-run] [--yes] [--interactive]  # Update local proxy listener settings and re-render active config.
│   ├── show [--no-mask] [--interactive]  # Show proxy endpoints for this machine.
│   ├── system [--interactive]  # Manage the Windows current-user system proxy with backup and restore.
│   │   ├── disable [--dry-run] [--interactive]  # Restore the Windows current-user proxy settings saved at enable time.
│   │   ├── enable [--dry-run] [--interactive]  # Enable Windows proxy for the ready local loopback HTTP listener.
│   │   └── show [--interactive]  # Show Windows current-user proxy status without changing it.
│   └── validate [--dry-run] [--interactive]  # Validate the current active Mihomo config.
├── setup [--home HOME] [--home-env HOME-ENV] [--url-env URL-ENV] [--proxy-auth-env PROXY-AUTH-ENV] [--subconverter-url-env SUBCONVERTER-URL-ENV] [--daemon] [--no-start] [--dry-run] [--interactive]  # Configure, install, validate, and start this machine in one command.
├── status [--interactive]  # Show this machine's ChatClash status.
└── sub [--interactive]  # Manage subscription-backed runtime config.
    ├── converter [--interactive]  # Install and manage the local subscription converter service.
    │   ├── install [--source SOURCE] [--repo REPO] [--version VERSION] [--force] [--dry-run] [--interactive]  # Install the local subscription converter binary.
    │   ├── logs [--tail TAIL] [--dry-run] [--interactive]  # Show local subscription converter logs.
    │   ├── start [--host HOST] [--port PORT] [--dry-run] [--interactive]  # Start the local subscription converter service.
    │   ├── status [--host HOST] [--port PORT] [--interactive]  # Show the local subscription converter service status.
    │   └── stop [--dry-run] [--interactive]  # Stop the local subscription converter service.
    ├── generate [SUBSCRIPTION-URL] [--subconverter-url SUBCONVERTER-URL] [--output OUTPUT] [--dry-run] [--yes] [--interactive]  # Generate a Clash-compatible config through subscription conversion.
    ├── set [--url-env URL-ENV] [--subconverter-url-env SUBCONVERTER-URL-ENV] [--subscription-url SUBSCRIPTION-URL] [--subconverter-url SUBCONVERTER-URL] [--interactive]  # Store subscription operator config through ChatEnv.
    ├── status [--interactive]  # Show redacted subscription config state.
    ├── update [--dry-run] [--no-validate] [--fetch-proxy FETCH-PROXY] [--interactive]  # Refresh the runtime config from the configured subscription.
    └── url [SUBSCRIPTION-URL] [--subconverter-url SUBCONVERTER-URL] [--show] [--interactive]  # Build a subconverter URL for the configured subscription.
```

## Command groups { #groups }

| Goal | Commands |
| --- | --- |
| [Install and configure the engine](installation.md) | `setup`, `init` |
| [Manage the proxy and its subscription](operations.md) | `status`, `proxy`, `mihomo`, `sub` |
| [Manage an SSPanel account, check subscription links, and check in](provider.md) | `provider` |

## Update contract

- Keep tests, README, this CLI tree page, and the changelog aligned whenever commands change.
- Sensitive options are shown by name only; never document subscription URLs, proxy auth values, or tokens.
- This package manages the current machine's ChatClash/Mihomo runtime and does not orchestrate remote hosts.
