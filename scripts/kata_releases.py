"""The Kata releases a production guest may run on, each pinned as a whole.

An SNP launch measurement covers the firmware, the guest kernel, the kernel
command line, the vCPU count and the CPU model. Most of them come from the
Kata release, so a new Kata version changes several of them, and the
measurement, together. A promotion may describe a guest of another version
only with the complete record below and only after
``recompute-snp-launch.py`` recomputed ``launch_measurement`` from the
official release archive and every live production report carried that same
value (``production_promotion.promote``).

``commit`` is the commit of the release tag and ``sha256`` the digest GitHub
publishes for the archive. ``vcpus``, ``vcpu_type`` and ``kernel_cmdline`` are
those of the gateway guest. ``recompute-kata-releases.yml`` recomputes every
record from its archive on each pull request that changes this file.

To add a version, add its record here and its CPU model to
``tee-measurements.schema.json``. Keep the version a rollback would return to.
Data only, no I/O.
"""
from __future__ import annotations

KATA_RELEASES = {
    "4.4.0": {
        "commit": "f9cbda4d235b345340bf461e4aaba8c89e841d8d",
        "url": (
            "https://github.com/kata-containers/kata-containers/releases/download/4.4.0/"
            "kata-static-4.4.0-amd64.tar.zst"
        ),
        "sha256": "ccbc0cbc591089d0c57012b78da64b23ef43e0bac0f869dc7bfebe8588c33986",
        "firmware": "./opt/kata/share/ovmf/AMDSEV.fd",
        "firmware_sha256": "3c035076febac495543a04a6e018755effa4d660f2a3d77c7a2bc1a451a978b7",
        "kernel": "./opt/kata/share/kata-containers/vmlinuz-6.18.62-211",
        "kernel_sha256": "e127fbb650655fa8bb1d9f6988ebe123ef1f27155b2b30843d9ef1dc4a4e373c",
        "vcpus": 9,
        "vcpu_type": "EPYC-v4",
        "kernel_cmdline": (
            "reboot=k panic=1 systemd.unit=kata-containers.target "
            "systemd.mask=systemd-networkd.service systemd.mask=systemd-networkd.socket "
            'dm-mod.create="dm-verity,,,ro,0 190464 verity 1 PARTUUID=98475355-01 PARTUUID=98475355-02 '
            "4096 4096 23808 0 sha256 fd408c49fce1a3de9e9d745074cd992100b4ba32009818eb3303947f100af006 "
            '4d51337f2a44fd32e6b21433456e9d81861f9a01dcfd92894453d4bfe0d9ed4b" '
            "root=/dev/dm-0 rootflags=ro rootfstype=erofs "
            "dm-mod.waitfor=PARTUUID=98475355-01,PARTUUID=98475355-02 "
            "agent.cdh_api_timeout=50 agent.launch_process_timeout=6 "
            "cgroup_no_v1=all systemd.unified_cgroup_hierarchy=1 "
            "agent.aa_kbc_params=cc_kbc::https://kbs.kubetee.ai agent.guest_components_rest_api=attestation "
            "selinux=0 "
            "kata.extension.coco.verity_params="
            "root_hash=46c7450fdf874ce4087fa7c888f744780a696cfa764691db79b5b6b2adfe0781,"
            "salt=410a8768965b0f41b778327e3b8e81a8d27822ca7b2c2a648e99774ddb970154,"
            "data_blocks=32000,data_block_size=4096,hash_block_size=4096 console=hvc0"
        ),
        "launch_measurement": (
            "364450991cf112515a0a77883e46daa33bfa28b19a1af6398bc7288981abea80a37ca4fd2052f1519cfec0c5ef5f65e6"
        ),
    },
    "4.5.0": {
        "commit": "9320643bebdd1a668e3924dca2763521047f418c",
        "url": (
            "https://github.com/kata-containers/kata-containers/releases/download/4.5.0/"
            "kata-static-4.5.0-amd64.tar.zst"
        ),
        "sha256": "959bbddf993cfb1d6ea2be6f1247f580d0ce6a27e6e1f63a9622b0cb751e10ad",
        "firmware": "./opt/kata/share/ovmf/AMDSEV.fd",
        "firmware_sha256": "3c035076febac495543a04a6e018755effa4d660f2a3d77c7a2bc1a451a978b7",
        "kernel": "./opt/kata/share/kata-containers/vmlinuz-6.18.62-216",
        "kernel_sha256": "618d628a759c0a2d2624858b428bf3198932d4d92cd418beebfa3897e04cb981",
        "vcpus": 9,
        "vcpu_type": "EPYC-Milan-v2",
        "kernel_cmdline": (
            "reboot=k panic=1 systemd.unit=kata-containers.target "
            "systemd.mask=systemd-networkd.service systemd.mask=systemd-networkd.socket "
            'dm-mod.create="dm-verity,,,ro,0 190464 verity 1 PARTUUID=a34afa9b-01 PARTUUID=a34afa9b-02 '
            "4096 4096 23808 0 sha256 b1096caa93dbc1b09f419d689a713a3331acabe749d4b2150d5824ee0fb84f7a "
            '22507e10ecd831333be86184c8eb0c29e47bb15efeb044e6cad422c023738f12" '
            "root=/dev/dm-0 rootflags=ro rootfstype=erofs "
            "dm-mod.waitfor=PARTUUID=a34afa9b-01,PARTUUID=a34afa9b-02 "
            "agent.cdh_api_timeout=50 agent.launch_process_timeout=6 "
            "cgroup_no_v1=all systemd.unified_cgroup_hierarchy=1 "
            "agent.aa_kbc_params=cc_kbc::https://kbs.kubetee.ai agent.guest_components_rest_api=attestation "
            "selinux=0 "
            "kata.extension.coco.verity_params="
            "root_hash=46c7450fdf874ce4087fa7c888f744780a696cfa764691db79b5b6b2adfe0781,"
            "salt=410a8768965b0f41b778327e3b8e81a8d27822ca7b2c2a648e99774ddb970154,"
            "data_blocks=32000,data_block_size=4096,hash_block_size=4096 console=hvc0"
        ),
        "launch_measurement": (
            "4641717b8069315bb4093cbd6ed0373195e10fb0c10714f2dcfc34e55c1faee84b416ae9e1b492dbef5110672cc5a71f"
        ),
    },
}
