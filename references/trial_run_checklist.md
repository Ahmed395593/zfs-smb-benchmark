# Trial-run checklist (requires physical access)

- [ ] Written authorization and a dedicated, disposable share recorded in the config
- [ ] Client wired to the server over 1 GbE; both ends negotiate 1000 Mb/s full duplex
- [ ] fio (or DiskSpd) installed; `fio --version` recorded
- [ ] Key-based SSH to the server works
- [ ] Share mapped; one file touched so the SMB dialect is visible
- [ ] windows_discovery, zfs_discovery, network_validation (optionally iperf3) collected into `$EV/discovery`
- [ ] Pre-flight is not FAIL; cache warning reviewed with the owner
- [ ] `plan` reviewed; smoke run first (`runtime_s` 20, `repetitions` 1)
- [ ] Full run; analyzer QA reviewed; report generated; cleanup confirmed

Status as delivered: none of the above has been executed against hardware (no authorized access). See README.
