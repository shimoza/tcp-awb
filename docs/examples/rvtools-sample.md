## vInfo
| VM | Powerstate | Template | SRM Placeholder | DNS Name | CPUs | Memory | NICs | Disks | Primary IP Address | Network #1 | Provisioned MiB | In Use MiB | EFI Secure boot | Firmware | HW version | Annotation | Licence | Software | Datacenter | Cluster | Host | OS according to the configuration file | OS according to the VMware Tools | VM ID | VM UUID |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CUST-Q7M4-web-01 | poweredOn | False | False | web-01.CUST-Q7M4-DOM-1 | 2 | 4096 | 1 | 1 | 10.20.30.1 | VLAN 120 Server | 45056 | 20480 | False | bios | 19 | Owner: CUST-Q7M4-PERS-1 | own subscription |  | CUST-Q7M4-SITE-1 | Cluster-01 | esx-01.CUST-Q7M4-DOM-1 | Red Hat Enterprise Linux 9 (64-bit) | Red Hat Enterprise Linux 9 (64-bit) | vm-101 | uuid-0001 |
| CUST-Q7M4-app-01 | poweredOn | False | False | app-01.CUST-Q7M4-DOM-1 | 4 | 16384 | 1 | 1 | 10.20.30.2 | VLAN 120 Server | 98304 | 40960 | False | bios | 19 |  |  |  | CUST-Q7M4-SITE-1 | Cluster-01 | esx-01.CUST-Q7M4-DOM-1 | Microsoft Windows Server 2019 (64-bit) | Microsoft Windows Server 2019 (64-bit) | vm-102 | uuid-0002 |
| CUST-Q7M4-db-01 | poweredOn | False | False | db-01.CUST-Q7M4-DOM-1 | 8 | 65536 | 1 | 2 | 10.20.30.3 | VLAN 120 Server | 679936 | 307200 | False | bios | 19 |  | own licences with Software Assurance for Windows and SQL Server | SQL Server 2019 Standard | CUST-Q7M4-SITE-1 | Cluster-01 | esx-01.CUST-Q7M4-DOM-1 | Microsoft Windows Server 2022 (64-bit) | Microsoft Windows Server 2022 (64-bit) | vm-103 | uuid-0003 |
| CUST-Q7M4-file-01 | poweredOn | False | False | file-01.CUST-Q7M4-DOM-1 | 4 | 16384 | 1 | 2 | 10.20.30.4 | VLAN 120 Server | 42000384 | 20992000 | False | bios | 19 |  |  |  | CUST-Q7M4-SITE-1 | Cluster-01 | esx-01.CUST-Q7M4-DOM-1 | Ubuntu Linux (64-bit) | Ubuntu Linux (64-bit) | vm-104 | uuid-0004 |
| CUST-Q7M4-old-01 | poweredOn | False | False | old-01.CUST-Q7M4-DOM-1 | 2 | 8192 | 1 | 1 | 10.20.30.5 | VLAN 120 Server | 69632 | 30720 | False | bios | 19 |  |  |  | CUST-Q7M4-SITE-1 | Cluster-01 | esx-01.CUST-Q7M4-DOM-1 | Microsoft Windows Server 2012 R2 (64-bit) | Microsoft Windows Server 2012 R2 (64-bit) | vm-105 | uuid-0005 |
| CUST-Q7M4-efi-01 | poweredOn | False | False | efi-01.CUST-Q7M4-DOM-1 | 4 | 16384 | 1 | 1 | 10.20.30.6 | VLAN 120 Server | 98304 | 40960 | True | efi | 19 |  | from the provider |  | CUST-Q7M4-SITE-1 | Cluster-01 | esx-01.CUST-Q7M4-DOM-1 | Microsoft Windows Server 2022 (64-bit) | Microsoft Windows Server 2022 (64-bit) | vm-106 | uuid-0006 |
| CUST-Q7M4-node-01 | poweredOn | False | False | node-01.CUST-Q7M4-DOM-1 | 4 | 32768 | 1 | 2 | 10.20.30.7 | VLAN 120 Server | 176128 | 71680 | False | bios | 19 |  |  |  | CUST-Q7M4-SITE-1 | Cluster-01 | esx-01.CUST-Q7M4-DOM-1 | Ubuntu Linux (64-bit) | Ubuntu Linux (64-bit) | vm-107 | uuid-0007 |
| CUST-Q7M4-san-01 | poweredOn | False | False | san-01.CUST-Q7M4-DOM-1 | 4 | 16384 | 1 | 2 | 10.20.30.8 | VLAN 120 Server | 159744 | 71680 | False | bios | 19 |  |  |  | CUST-Q7M4-SITE-1 | Cluster-01 | esx-01.CUST-Q7M4-DOM-1 | Ubuntu Linux (64-bit) | Ubuntu Linux (64-bit) | vm-108 | uuid-0008 |
| CUST-Q7M4-many-01 | poweredOn | False | False | many-01.CUST-Q7M4-DOM-1 | 8 | 32768 | 1 | 26 | 10.20.30.9 | VLAN 120 Server | 329728 | 148480 | False | bios | 19 |  |  |  | CUST-Q7M4-SITE-1 | Cluster-01 | esx-01.CUST-Q7M4-DOM-1 | Ubuntu Linux (64-bit) | Ubuntu Linux (64-bit) | vm-109 | uuid-0009 |
| CUST-Q7M4-test-01 | poweredOff | False | False | test-01.CUST-Q7M4-DOM-1 | 1 | 2048 | 1 | 1 | 10.20.30.10 | VLAN 120 Server | 22528 | 10240 | False | bios | 19 |  |  |  | CUST-Q7M4-SITE-1 | Cluster-01 | esx-01.CUST-Q7M4-DOM-1 | Ubuntu Linux (64-bit) |  | vm-110 | uuid-000a |
| CUST-Q7M4-key-01 | poweredOn | False | False | key-01.CUST-Q7M4-DOM-1 | 2 | 8192 | 1 | 1 | 10.20.30.11 | VLAN 120 Server | 49152 | 20480 | False | bios | 19 |  |  |  | CUST-Q7M4-SITE-1 | Cluster-01 | esx-01.CUST-Q7M4-DOM-1 | SUSE Linux Enterprise 15 (64-bit) | SUSE Linux Enterprise 15 (64-bit) | vm-111 | uuid-000b |
| CUST-Q7M4-ora-01 | poweredOn | False | False | ora-01.CUST-Q7M4-DOM-1 | 8 | 65536 | 1 | 2 | 10.20.30.12 | VLAN 120 Server | 208896 | 71680 | False | bios | 19 |  | own licences | Oracle Database 19c Enterprise | CUST-Q7M4-SITE-1 | Cluster-01 | esx-01.CUST-Q7M4-DOM-1 | Oracle Linux 8 (64-bit) | Oracle Linux 8 (64-bit) | vm-112 | uuid-000c |

## vCPU
| VM | Powerstate | CPUs | Sockets | Cores p/s | VM UUID |
| --- | --- | --- | --- | --- | --- |
| CUST-Q7M4-web-01 | poweredOn | 2 | 1 | 2 | uuid-0001 |
| CUST-Q7M4-app-01 | poweredOn | 4 | 1 | 4 | uuid-0002 |
| CUST-Q7M4-db-01 | poweredOn | 8 | 1 | 8 | uuid-0003 |
| CUST-Q7M4-file-01 | poweredOn | 4 | 1 | 4 | uuid-0004 |
| CUST-Q7M4-old-01 | poweredOn | 2 | 1 | 2 | uuid-0005 |
| CUST-Q7M4-efi-01 | poweredOn | 4 | 1 | 4 | uuid-0006 |
| CUST-Q7M4-node-01 | poweredOn | 4 | 1 | 4 | uuid-0007 |
| CUST-Q7M4-san-01 | poweredOn | 4 | 1 | 4 | uuid-0008 |
| CUST-Q7M4-many-01 | poweredOn | 8 | 1 | 8 | uuid-0009 |
| CUST-Q7M4-test-01 | poweredOff | 1 | 1 | 1 | uuid-000a |
| CUST-Q7M4-key-01 | poweredOn | 2 | 1 | 2 | uuid-000b |
| CUST-Q7M4-ora-01 | poweredOn | 8 | 1 | 8 | uuid-000c |

## vMemory
| VM | Powerstate | Size MiB | Overhead | Consumed | VM UUID |
| --- | --- | --- | --- | --- | --- |
| CUST-Q7M4-web-01 | poweredOn | 4096 | 60 | 2048 | uuid-0001 |
| CUST-Q7M4-app-01 | poweredOn | 16384 | 60 | 8192 | uuid-0002 |
| CUST-Q7M4-db-01 | poweredOn | 65536 | 60 | 32768 | uuid-0003 |
| CUST-Q7M4-file-01 | poweredOn | 16384 | 60 | 8192 | uuid-0004 |
| CUST-Q7M4-old-01 | poweredOn | 8192 | 60 | 4096 | uuid-0005 |
| CUST-Q7M4-efi-01 | poweredOn | 16384 | 60 | 8192 | uuid-0006 |
| CUST-Q7M4-node-01 | poweredOn | 32768 | 60 | 16384 | uuid-0007 |
| CUST-Q7M4-san-01 | poweredOn | 16384 | 60 | 8192 | uuid-0008 |
| CUST-Q7M4-many-01 | poweredOn | 32768 | 60 | 16384 | uuid-0009 |
| CUST-Q7M4-test-01 | poweredOff | 2048 | 60 | 1024 | uuid-000a |
| CUST-Q7M4-key-01 | poweredOn | 8192 | 60 | 4096 | uuid-000b |
| CUST-Q7M4-ora-01 | poweredOn | 65536 | 60 | 32768 | uuid-000c |

## vDisk
| VM | Powerstate | Template | Disk | Disk Key | Capacity MiB | Raw | Disk Mode | Sharing mode | Thin | Controller | Shared Bus | Path | Raw LUN ID | Raw Comp. Mode | VM UUID |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CUST-Q7M4-web-01 | poweredOn | False | Hard disk 1 | 2000 | 40960 | False | persistent | sharingNone | True | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-web-01/CUST-Q7M4-web-01_1.vmdk |  |  | uuid-0001 |
| CUST-Q7M4-app-01 | poweredOn | False | Hard disk 1 | 2000 | 81920 | False | persistent | sharingNone | True | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-app-01/CUST-Q7M4-app-01_1.vmdk |  |  | uuid-0002 |
| CUST-Q7M4-db-01 | poweredOn | False | Hard disk 1 | 2000 | 102400 | False | persistent | sharingNone | True | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-db-01/CUST-Q7M4-db-01_1.vmdk |  |  | uuid-0003 |
| CUST-Q7M4-db-01 | poweredOn | False | Hard disk 2 | 2001 | 512000 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-db-01/CUST-Q7M4-db-01_2.vmdk |  |  | uuid-0003 |
| CUST-Q7M4-file-01 | poweredOn | False | Hard disk 1 | 2000 | 40960 | False | persistent | sharingNone | True | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-file-01/CUST-Q7M4-file-01_1.vmdk |  |  | uuid-0004 |
| CUST-Q7M4-file-01 | poweredOn | False | Hard disk 2 | 2001 | 41943040 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-file-01/CUST-Q7M4-file-01_2.vmdk |  |  | uuid-0004 |
| CUST-Q7M4-old-01 | poweredOn | False | Hard disk 1 | 2000 | 61440 | False | persistent | sharingNone | True | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-old-01/CUST-Q7M4-old-01_1.vmdk |  |  | uuid-0005 |
| CUST-Q7M4-efi-01 | poweredOn | False | Hard disk 1 | 2000 | 81920 | False | persistent | sharingNone | True | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-efi-01/CUST-Q7M4-efi-01_1.vmdk |  |  | uuid-0006 |
| CUST-Q7M4-node-01 | poweredOn | False | Hard disk 1 | 2000 | 40960 | False | persistent | sharingNone | True | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-node-01/CUST-Q7M4-node-01_1.vmdk |  |  | uuid-0007 |
| CUST-Q7M4-node-01 | poweredOn | False | Hard disk 2 | 2001 | 102400 | False | persistent | sharingMultiWriter | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-node-01/CUST-Q7M4-node-01_2.vmdk |  |  | uuid-0007 |
| CUST-Q7M4-san-01 | poweredOn | False | Hard disk 1 | 2000 | 40960 | False | persistent | sharingNone | True | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-san-01/CUST-Q7M4-san-01_1.vmdk |  |  | uuid-0008 |
| CUST-Q7M4-san-01 | poweredOn | False | Hard disk 2 | 2001 | 102400 | True | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-san-01/CUST-Q7M4-san-01_2.vmdk | naa.6000-01 | physicalMode | uuid-0008 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 1 | 2000 | 40960 | False | persistent | sharingNone | True | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_1.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 2 | 2001 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_2.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 3 | 2002 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_3.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 4 | 2003 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_4.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 5 | 2004 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_5.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 6 | 2005 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_6.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 7 | 2006 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_7.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 8 | 2007 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_8.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 9 | 2008 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_9.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 10 | 2009 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_10.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 11 | 2010 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_11.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 12 | 2011 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_12.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 13 | 2012 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_13.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 14 | 2013 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_14.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 15 | 2014 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_15.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 16 | 2015 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_16.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 17 | 2016 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_17.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 18 | 2017 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_18.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 19 | 2018 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_19.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 20 | 2019 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_20.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 21 | 2020 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_21.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 22 | 2021 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_22.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 23 | 2022 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_23.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 24 | 2023 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_24.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 25 | 2024 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_25.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-many-01 | poweredOn | False | Hard disk 26 | 2025 | 10240 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-many-01/CUST-Q7M4-many-01_26.vmdk |  |  | uuid-0009 |
| CUST-Q7M4-test-01 | poweredOff | False | Hard disk 1 | 2000 | 20480 | False | persistent | sharingNone | True | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-test-01/CUST-Q7M4-test-01_1.vmdk |  |  | uuid-000a |
| CUST-Q7M4-key-01 | poweredOn | False | Hard disk 1 | 2000 | 40960 | False | persistent | sharingNone | True | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-key-01/CUST-Q7M4-key-01_1.vmdk |  |  | uuid-000b |
| CUST-Q7M4-ora-01 | poweredOn | False | Hard disk 1 | 2000 | 40960 | False | persistent | sharingNone | True | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-ora-01/CUST-Q7M4-ora-01_1.vmdk |  |  | uuid-000c |
| CUST-Q7M4-ora-01 | poweredOn | False | Hard disk 2 | 2001 | 102400 | False | persistent | sharingNone | False | VMware paravirtual SCSI | noSharing | [datastore-01] CUST-Q7M4-ora-01/CUST-Q7M4-ora-01_2.vmdk |  |  | uuid-000c |

## vNetwork
| VM | Powerstate | NIC label | Adapter | Network | Switch | Connected | Mac Address | IPv4 Address | VM UUID |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CUST-Q7M4-web-01 | poweredOn | Network adapter 1 | Vmxnet3 | VLAN 120 Server | vSwitch0 | True | MAC-01 | 10.20.30.1 | uuid-0001 |
| CUST-Q7M4-app-01 | poweredOn | Network adapter 1 | Vmxnet3 | VLAN 120 Server | vSwitch0 | True | MAC-02 | 10.20.30.2 | uuid-0002 |
| CUST-Q7M4-db-01 | poweredOn | Network adapter 1 | Vmxnet3 | VLAN 120 Server | vSwitch0 | True | MAC-03 | 10.20.30.3 | uuid-0003 |
| CUST-Q7M4-file-01 | poweredOn | Network adapter 1 | Vmxnet3 | VLAN 120 Server | vSwitch0 | True | MAC-04 | 10.20.30.4 | uuid-0004 |
| CUST-Q7M4-old-01 | poweredOn | Network adapter 1 | Vmxnet3 | VLAN 120 Server | vSwitch0 | True | MAC-05 | 10.20.30.5 | uuid-0005 |
| CUST-Q7M4-efi-01 | poweredOn | Network adapter 1 | Vmxnet3 | VLAN 120 Server | vSwitch0 | True | MAC-06 | 10.20.30.6 | uuid-0006 |
| CUST-Q7M4-node-01 | poweredOn | Network adapter 1 | Vmxnet3 | VLAN 120 Server | vSwitch0 | True | MAC-07 | 10.20.30.7 | uuid-0007 |
| CUST-Q7M4-san-01 | poweredOn | Network adapter 1 | Vmxnet3 | VLAN 120 Server | vSwitch0 | True | MAC-08 | 10.20.30.8 | uuid-0008 |
| CUST-Q7M4-many-01 | poweredOn | Network adapter 1 | Vmxnet3 | VLAN 120 Server | vSwitch0 | True | MAC-09 | 10.20.30.9 | uuid-0009 |
| CUST-Q7M4-test-01 | poweredOff | Network adapter 1 | Vmxnet3 | VLAN 120 Server | vSwitch0 | True | MAC-0a | 10.20.30.10 | uuid-000a |
| CUST-Q7M4-key-01 | poweredOn | Network adapter 1 | Vmxnet3 | VLAN 120 Server | vSwitch0 | True | MAC-0b | 10.20.30.11 | uuid-000b |
| CUST-Q7M4-ora-01 | poweredOn | Network adapter 1 | Vmxnet3 | VLAN 120 Server | vSwitch0 | True | MAC-0c | 10.20.30.12 | uuid-000c |

## vUSB
| VM | Powerstate | Device Node | Device Type | Connected | Family | Speed | VM UUID |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CUST-Q7M4-key-01 | poweredOn | USB 1 | HID | True | vendorSpecific | low | uuid-000b |

## vSnapshot
| VM | Powerstate | Name | Description | Date / time | Filename | Size MiB (vmsn) | Size MiB (total) | VM UUID |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CUST-Q7M4-app-01 | poweredOn | before update |  | 2026/11/02 08:15:00 | CUST-Q7M4-app-01-Snapshot1.vmsn | 12 | 2048 | uuid-0002 |

## vTools
| VM | Powerstate | Tools | Tools Version | Upgradeable | VM UUID |
| --- | --- | --- | --- | --- | --- |
| CUST-Q7M4-web-01 | poweredOn | toolsOk | 12352 | False | uuid-0001 |
| CUST-Q7M4-app-01 | poweredOn | toolsOk | 12352 | False | uuid-0002 |
| CUST-Q7M4-db-01 | poweredOn | toolsOk | 12352 | False | uuid-0003 |
| CUST-Q7M4-file-01 | poweredOn | toolsOk | 12352 | False | uuid-0004 |
| CUST-Q7M4-old-01 | poweredOn | toolsOk | 12352 | False | uuid-0005 |
| CUST-Q7M4-efi-01 | poweredOn | toolsOk | 12352 | False | uuid-0006 |
| CUST-Q7M4-node-01 | poweredOn | toolsOk | 12352 | False | uuid-0007 |
| CUST-Q7M4-san-01 | poweredOn | toolsOk | 12352 | False | uuid-0008 |
| CUST-Q7M4-many-01 | poweredOn | toolsOk | 12352 | False | uuid-0009 |
| CUST-Q7M4-test-01 | poweredOff | toolsOk | 12352 | False | uuid-000a |
| CUST-Q7M4-key-01 | poweredOn | toolsOk | 12352 | False | uuid-000b |
| CUST-Q7M4-ora-01 | poweredOn | toolsOk | 12352 | False | uuid-000c |

## vMetaData
| RVTools major version | RVTools version |
| --- | --- |
| 4 | 4.7.1.4 |
