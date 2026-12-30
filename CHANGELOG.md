# Changelog

## [1.28.0](https://github.com/nominal-io/instro/compare/instro-v1.27.0...instro-v1.28.0) (2026-12-30)


### Features

* **lib:** catalog installed drivers for construction and description ([#824](https://github.com/nominal-io/instro/issues/824)) ([10edf47](https://github.com/nominal-io/instro/commit/10edf47613b8c77ad4891bc57a691fe074b124f6))
* **lib:** describe instrument methods and invoke them with JSON arguments ([#823](https://github.com/nominal-io/instro/issues/823)) ([9efea79](https://github.com/nominal-io/instro/commit/9efea795358c8ffdca361ee5f13494da279fa00a))
* **opcua:** register OpcUaDevice in the driver catalog ([#853](https://github.com/nominal-io/instro/issues/853)) ([ad42f24](https://github.com/nominal-io/instro/commit/ad42f2489545e4d21dc6caa8aaa2ee47d8cf33b2))


### Bug Fixes

* **awg:** reject set_offset on a StaticValue carrier ([#557](https://github.com/nominal-io/instro/issues/557)) ([ad6ded1](https://github.com/nominal-io/instro/commit/ad6ded13601bf69ec605c43d8228b4ef2c2d1511))
* **dmm:** guard _measurement_config with the resource lock ([#577](https://github.com/nominal-io/instro/issues/577)) ([f2ea5ff](https://github.com/nominal-io/instro/commit/f2ea5ffd5504de8becc201c54c83f2d1d92496f7))
* **i2c:** allow negative values in DataFormat.raw_from_float ([#839](https://github.com/nominal-io/instro/issues/839)) ([32ec161](https://github.com/nominal-io/instro/commit/32ec161f70660881b6c03ebea4ae2bc2a567d937))
* **i2c:** allow negative values in signed unscaled DataFormat.raw_from_float ([32ec161](https://github.com/nominal-io/instro/commit/32ec161f70660881b6c03ebea4ae2bc2a567d937)), closes [#838](https://github.com/nominal-io/instro/issues/838)
* **modbus:** serialize device open and close on the transport lock ([#822](https://github.com/nominal-io/instro/issues/822)) ([5de51d0](https://github.com/nominal-io/instro/commit/5de51d0e0dc3c6b6dbf9a3040a25fc7426c1763f))
* **publishers:** keep QueuedPublisher draining after a publish error ([#731](https://github.com/nominal-io/instro/issues/731)) ([ac381f4](https://github.com/nominal-io/instro/commit/ac381f4956e844a64821bab35bf5c6d3d859a094))
* **scope:** fix tektronix mso driver fetch waveform truncation ([#566](https://github.com/nominal-io/instro/issues/566)) ([77105c7](https://github.com/nominal-io/instro/commit/77105c7226edacb2a81bd7b897f62b01b3b044dc))
* **scope:** remove 1k point limit on Keysight 1200 series scope ([#601](https://github.com/nominal-io/instro/issues/601)) ([ab2fce2](https://github.com/nominal-io/instro/commit/ab2fce289731f148da01b02a640be41afe351f51))
* **scope:** wait for STOPPED instead of digitize after single() ([#783](https://github.com/nominal-io/instro/issues/783)) ([cfe5a06](https://github.com/nominal-io/instro/commit/cfe5a069dbd9f158565dc26202cb9c959f1426e7))


### Performance Improvements

* **awg:** check Arbitrary samples in C, 1.7x faster for 65k floats ([#692](https://github.com/nominal-io/instro/issues/692)) ([96c05b7](https://github.com/nominal-io/instro/commit/96c05b7409c4e1805152ca56ac39fb0551634893))

## [1.27.0](https://github.com/nominal-io/instro/compare/instro-v1.26.0...instro-v1.27.0) (2026-12-15)


### Features

* **docs:** add QCoDeS instruments to the instrument database ([#781](https://github.com/nominal-io/instro/issues/781)) ([6dcce2d](https://github.com/nominal-io/instro/commit/6dcce2d0d4ae13ed83356185ebc3e6a72ac64c65))
* **qcodes:** publish QCoDeS instruments through instro publishers ([#780](https://github.com/nominal-io/instro/issues/780)) ([a2d6a89](https://github.com/nominal-io/instro/commit/a2d6a8945b0d0a68cf6aa7c501dd9068eedef504))
* remove Python &lt;3.15 cap and test 3.15 in CI ([#804](https://github.com/nominal-io/instro/issues/804)) ([c01c066](https://github.com/nominal-io/instro/commit/c01c066d016ae2fba5d7b3205dcbefc015df86f0))
* **unstable:** add CanDevice, a DBC-driven CAN client ([#835](https://github.com/nominal-io/instro/issues/835)) ([4c2fa92](https://github.com/nominal-io/instro/commit/4c2fa920781f4462847ecee5f97b4f1179ed03de))
* **unstable:** add counter inputs and an NI-DAQmx counter driver ([#837](https://github.com/nominal-io/instro/issues/837)) ([71aa3b3](https://github.com/nominal-io/instro/commit/71aa3b35a5f40b78f763c14ce41aecb81dc15c16))

## [1.26.0](https://github.com/nominal-io/instro/compare/instro-v1.25.0...instro-v1.26.0) (2026-12-01)


### Features

* **docs:** thumbnail gallery for the supported instruments page ([#800](https://github.com/nominal-io/instro/issues/800)) ([9126ec6](https://github.com/nominal-io/instro/commit/9126ec61f7988259b18b628b2f0bfff6a9dd5dd3))
* **opcua:** add a terminal address space explorer ([#802](https://github.com/nominal-io/instro/issues/802)) ([07ebf17](https://github.com/nominal-io/instro/commit/07ebf17849be69830b2755ad5cd0f437de81f7db))

## [1.25.0](https://github.com/nominal-io/instro/compare/instro-v1.24.0...instro-v1.25.0) (2026-12-01)


### Features

* **dmm:** add Fluke 8808A RS-232 DMM driver (unstable) ([#629](https://github.com/nominal-io/instro/issues/629)) ([4aaaf15](https://github.com/nominal-io/instro/commit/4aaaf15118c52b53fc1eb0f4d3010422d4821909))
* **docs:** add a searchable instrument database tab ([#763](https://github.com/nominal-io/instro/issues/763)) ([58d4013](https://github.com/nominal-io/instro/commit/58d401345533b3cf91cad101ae5218b9ac64e780))
* **opcua:** add a config-driven OPC UA device ([#789](https://github.com/nominal-io/instro/issues/789)) ([20435fd](https://github.com/nominal-io/instro/commit/20435fde791f4a7b4f5e43a3d0d512783ffec468))
* **opcua:** add connection lifecycle and discovery ([#756](https://github.com/nominal-io/instro/issues/756)) ([a30febe](https://github.com/nominal-io/instro/commit/a30febeeb2f64770c39c08588e668daf03987023))
* **opcua:** add native Python value types ([#754](https://github.com/nominal-io/instro/issues/754)) ([17c2a9f](https://github.com/nominal-io/instro/commit/17c2a9f82ae6b297847771362a41f229a42efce3))
* **opcua:** add navigation and ordered reads ([#758](https://github.com/nominal-io/instro/issues/758)) ([e9315ac](https://github.com/nominal-io/instro/commit/e9315ac43c4c3af27224c3b403250dbecf8d0e4c))
* **opcua:** add subscriptions and fallback polling ([#759](https://github.com/nominal-io/instro/issues/759)) ([9197d02](https://github.com/nominal-io/instro/commit/9197d022d2484c7a62bc4d47c3f1cf879ae09c62))
* **opcua:** automate releases and add the install extra ([#792](https://github.com/nominal-io/instro/issues/792)) ([183b1e1](https://github.com/nominal-io/instro/commit/183b1e194b125e5396f8a5d6c51ffa4b1201060e))
* **opcua:** expose authentication and connection settings ([#757](https://github.com/nominal-io/instro/issues/757)) ([fed2eae](https://github.com/nominal-io/instro/commit/fed2eae9ab5aff4eba3d1e9aeecb5ab06d86e904))
* **opcua:** promote the Python client to instro.opcua ([#791](https://github.com/nominal-io/instro/issues/791)) ([907e42f](https://github.com/nominal-io/instro/commit/907e42fdd5d4db276855e9df0426ed0cc32c3335))

## [1.24.0](https://github.com/nominal-io/instro/compare/instro-v1.23.0...instro-v1.24.0) (2026-11-17)


### Features

* **dmm:** add VirtualDMM, a simulated DMM with no transport or server ([#649](https://github.com/nominal-io/instro/issues/649)) ([c702650](https://github.com/nominal-io/instro/commit/c702650e30fda5c5d04f3a4823d63014719d5c82))
* **eload:** add VirtualELoad, a simulated e-load with no transport or server ([#702](https://github.com/nominal-io/instro/issues/702)) ([4558d84](https://github.com/nominal-io/instro/commit/4558d84d243418ecc6a3e14096696185596b2b82))
* flatten the public import namespace ([#724](https://github.com/nominal-io/instro/issues/724)) ([330df85](https://github.com/nominal-io/instro/commit/330df85e6f58239f974795682094a6ec909252bf))
* **lib:** add notebook cards and Nominal connection options ([#711](https://github.com/nominal-io/instro/issues/711)) ([4a74c5f](https://github.com/nominal-io/instro/commit/4a74c5fe00acf42bfa5373b61f5161dff60472be))
* **lib:** make instro importable without the nominal package ([#729](https://github.com/nominal-io/instro/issues/729)) ([7bd4b77](https://github.com/nominal-io/instro/commit/7bd4b77bfbe599f6f4c820c31944134c40ea2cfe))
* **psu:** add VirtualPSU, a simulated PSU with no transport or server ([#705](https://github.com/nominal-io/instro/issues/705)) ([d2af329](https://github.com/nominal-io/instro/commit/d2af329073f5152560270e8d7cd17a90fa2a1863))
* **publisher:** add plotly publisher ([#707](https://github.com/nominal-io/instro/issues/707)) ([38d696a](https://github.com/nominal-io/instro/commit/38d696a944ca74bcb662a78e8d6fbd2ead34e46c))
* **publisher:** filepublisher accepts file like object ([#714](https://github.com/nominal-io/instro/issues/714)) ([b4bdbc7](https://github.com/nominal-io/instro/commit/b4bdbc7377809ef07dd7971b4718d6816673dc29))
* **pymeasure:** publish pymeasure instruments through instro publishers ([#733](https://github.com/nominal-io/instro/issues/733)) ([17b34f0](https://github.com/nominal-io/instro/commit/17b34f038abeb582c228c981390599efedbad553))
* **scope:** add VirtualScope, a simulated scope with no transport or server ([#706](https://github.com/nominal-io/instro/issues/706)) ([14e38d0](https://github.com/nominal-io/instro/commit/14e38d09e6c4baba22c570c4cb8335da0fedc592))


### Bug Fixes

* **ci:** build Rust on Ubuntu 26.04 runners ([#765](https://github.com/nominal-io/instro/issues/765)) ([043d903](https://github.com/nominal-io/instro/commit/043d903d71a5a85edeaa45fd5755073f46e9b5f6)), closes [#764](https://github.com/nominal-io/instro/issues/764)
* **ci:** unify Rust toolchain before parallel docs builds ([#697](https://github.com/nominal-io/instro/issues/697)) ([b91f43a](https://github.com/nominal-io/instro/commit/b91f43a00d623dd2f26d4169d013a5686b7e1f5e))

## [1.23.0](https://github.com/nominal-io/instro/compare/instro-v1.22.0...instro-v1.23.0) (2026-10-28)


### Features

* **unstable/dmm:** add Fluke 8845A driver wrapping Agilent34401A ([#668](https://github.com/nominal-io/instro/issues/668)) ([f2c1284](https://github.com/nominal-io/instro/commit/f2c1284794ff5824807c52aecd3b02b83833038f))
* **unstable/scope:** add Keysight 3000T X-Series oscilloscope driver ([#667](https://github.com/nominal-io/instro/issues/667)) ([af43270](https://github.com/nominal-io/instro/commit/af43270ef472e8a472d83780dfa50759a9dc8fda))

## [1.22.0](https://github.com/nominal-io/instro/compare/instro-v1.21.0...instro-v1.22.0) (2026-10-23)


### Features

* **discover:** add dataclass for discovered instruments with driver and config builders ([#620](https://github.com/nominal-io/instro/issues/620)) ([311aee4](https://github.com/nominal-io/instro/commit/311aee4ae227205b773e6cc9c523df9ea7e7ce03))
* **dmm:** add per-function read shorthands to InstroDMM ([#559](https://github.com/nominal-io/instro/issues/559)) ([c11e7ae](https://github.com/nominal-io/instro/commit/c11e7aee7dc88ecf064cf6acf2d8f456d4c3f324))
* **docs:** port sdk mkdocs to sphinx ([#583](https://github.com/nominal-io/instro/issues/583)) ([e758e73](https://github.com/nominal-io/instro/commit/e758e73c1d4e2b4ae9420bafd043b909d4399334))
* **eload:** move rigol dl30xx driver from contrib to core ([#642](https://github.com/nominal-io/instro/issues/642)) ([dfb672b](https://github.com/nominal-io/instro/commit/dfb672b81de3813b66221e5f3d37c30b0e18d61f))
* **psu:** add GW Instek GPD3303D driver ([#651](https://github.com/nominal-io/instro/issues/651)) ([460e8ce](https://github.com/nominal-io/instro/commit/460e8ce56a9bd65fcdbe9a03935c8cbc4f367704))
* **psu:** add InstroPSU.apply for one-call channel bring-up ([#560](https://github.com/nominal-io/instro/issues/560)) ([1509827](https://github.com/nominal-io/instro/commit/1509827d28961fdd13c9d7cdc8ba7d080e7cf018))
* **psu:** add OVP/OCP trip clear and query methods ([#599](https://github.com/nominal-io/instro/issues/599)) ([90f2ceb](https://github.com/nominal-io/instro/commit/90f2ceba72cb02b87d80206f82d9b294ec112670))
* **psu:** implement get_operating_mode for RigolDP800 ([#598](https://github.com/nominal-io/instro/issues/598)) ([2bb81f4](https://github.com/nominal-io/instro/commit/2bb81f436c24bf3f292b32b7fdcce279f2e0c601))
* **unstable:** sdr first pass ([#447](https://github.com/nominal-io/instro/issues/447)) ([a64cd13](https://github.com/nominal-io/instro/commit/a64cd131ed4f2b9110a65367822ba740f8c59f76))


### Bug Fixes

* **deps:** update nominal and fix security alerts ([#666](https://github.com/nominal-io/instro/issues/666)) ([1aa8ca0](https://github.com/nominal-io/instro/commit/1aa8ca0fd6a039257846599b4701e5c1c11ba549))
* **just:** run clippy --fix in fix-rust recipe ([#568](https://github.com/nominal-io/instro/issues/568)) ([964921d](https://github.com/nominal-io/instro/commit/964921dda4b1b7811195de8e570c2ba5d9b27eb1))

## [1.21.0](https://github.com/nominal-io/instro/compare/instro-v1.20.0...instro-v1.21.0) (2026-09-18)


### Features

* **dewesoftx:** add dewesoftx daq driver ([#443](https://github.com/nominal-io/instro/issues/443)) ([905422d](https://github.com/nominal-io/instro/commit/905422dd0f7c1209008e9a9786557afcba36f88d))


### Bug Fixes

* correct PSB mode select to reflect CV only ([#525](https://github.com/nominal-io/instro/issues/525)) ([009ab0c](https://github.com/nominal-io/instro/commit/009ab0ca957d645b657b8117aeddf860b46856d5))
* **dmm:** release the driver and reset apply state when close() fails ([#534](https://github.com/nominal-io/instro/issues/534)) ([a8c0aea](https://github.com/nominal-io/instro/commit/a8c0aeaada9de15c5db0e4bb9070b45dd655c4b3))

## [1.20.0](https://github.com/nominal-io/instro/compare/instro-v1.19.0...instro-v1.20.0) (2026-09-09)


### Features

* **scope:** json config-driven instrument creation ([#460](https://github.com/nominal-io/instro/issues/460)) ([1d1c4f8](https://github.com/nominal-io/instro/commit/1d1c4f8c4196a2d4aa3223ac4bf0ef1eccb038c7))

## [1.19.0](https://github.com/nominal-io/instro/compare/instro-v1.18.1...instro-v1.19.0) (2026-09-07)


### Features

* **psu,eload:** add support for EA PSB 10000 series ([#379](https://github.com/nominal-io/instro/issues/379)) ([b155819](https://github.com/nominal-io/instro/commit/b155819621296a63778405a77232c95fd71e8222))


### Bug Fixes

* **eload:** cache mode only after the driver confirms set_mode ([#485](https://github.com/nominal-io/instro/issues/485)) ([9ccbf0a](https://github.com/nominal-io/instro/commit/9ccbf0ab4c84fc229a305a21e30f3bd1c1db56eb))

## [1.18.1](https://github.com/nominal-io/instro/compare/instro-v1.18.0...instro-v1.18.1) (2026-09-04)


### Bug Fixes

* **read_batch:** read measurements from background daemon fetch ([#465](https://github.com/nominal-io/instro/issues/465)) ([98a7832](https://github.com/nominal-io/instro/commit/98a7832a18f4e77c0010ef6e717356a9962453e3))

## [1.18.0](https://github.com/nominal-io/instro/compare/instro-v1.17.0...instro-v1.18.0) (2026-09-04)


### ⚠ BREAKING CHANGES

* **awg:** graduate InstroAWG from instro-unstable to instro ([#453](https://github.com/nominal-io/instro/issues/453))

### Features

* **awg:** add awg to idn map ([#475](https://github.com/nominal-io/instro/issues/475)) ([1b8e3c5](https://github.com/nominal-io/instro/commit/1b8e3c5778df2a19f58e44dc4e448138e6135f6f))
* **awg:** graduate InstroAWG from instro-unstable to instro ([#453](https://github.com/nominal-io/instro/issues/453)) ([ed9adfd](https://github.com/nominal-io/instro/commit/ed9adfd9f4aba9d5ea796769981e09736be06d1a))


### Bug Fixes

* **ci:** mint a GitHub App token for release-please instead of the shared PAT ([#469](https://github.com/nominal-io/instro/issues/469)) ([3b8cab8](https://github.com/nominal-io/instro/commit/3b8cab8d8fec31c90fcb6f50bd15af3dc4eead38))


### Documentation

* **agents:** document Release-As scoping for release-please overrides ([#478](https://github.com/nominal-io/instro/issues/478)) ([3bbf55a](https://github.com/nominal-io/instro/commit/3bbf55a6d501244eac13aa6b6ed704cd6909b2d7)), closes [#476](https://github.com/nominal-io/instro/issues/476)

## [1.17.0](https://github.com/nominal-io/instro/compare/instro-v1.16.0...instro-v1.17.0) (2026-09-03)


### Features

* **unstable:** add motor-controller HAL and VESC 6 CAN driver ([#386](https://github.com/nominal-io/instro/issues/386)) ([e7f9627](https://github.com/nominal-io/instro/commit/e7f9627cefb8c48e7e2f50c45b488ec6a0e02f68))


### Bug Fixes

* **daq:** wait for a full fresh batch in read_batch() ([#457](https://github.com/nominal-io/instro/issues/457)) ([9245b70](https://github.com/nominal-io/instro/commit/9245b70aca84658f856900818be002050ca2dee7))

## [1.16.0](https://github.com/nominal-io/instro/compare/instro-v1.15.0...instro-v1.16.0) (2026-09-02)


### Features

* **unstable:** add VNA category and NanoVNA driver ([#439](https://github.com/nominal-io/instro/issues/439)) ([20dc3ea](https://github.com/nominal-io/instro/commit/20dc3eaea5d3dca60b99cab01dd7502a1394f7e4))


### Bug Fixes

* **awg:** standardize sample_rate in arbitrary waveforms ([#442](https://github.com/nominal-io/instro/issues/442)) ([f0e2432](https://github.com/nominal-io/instro/commit/f0e2432e747fcc66964b5b16311b3b95cad90bae))

## [1.15.0](https://github.com/nominal-io/instro/compare/instro-v1.14.0...instro-v1.15.0) (2026-08-31)


### Features

* publish categorical instrument reads as Measurement ([#445](https://github.com/nominal-io/instro/issues/445)) ([6ccce83](https://github.com/nominal-io/instro/commit/6ccce834b59f67753c192374c4154d0901d8bb3a))

## [1.14.0](https://github.com/nominal-io/instro/compare/instro-v1.13.0...instro-v1.14.0) (2026-08-28)


### Features

* **awg:** add burst to Keysight 33521B driver ([#405](https://github.com/nominal-io/instro/issues/405)) ([bc38a6b](https://github.com/nominal-io/instro/commit/bc38a6b183904c00718d92b8f407dda031fa6e43))
* **awg:** add sweep to Keysight 33521B driver ([#410](https://github.com/nominal-io/instro/issues/410)) ([a55974c](https://github.com/nominal-io/instro/commit/a55974c1cbecc561e721440556dc2031dd3d0faa))
* **awg:** use bulk download for small LAN waveforms ([#432](https://github.com/nominal-io/instro/issues/432)) ([bde7b1e](https://github.com/nominal-io/instro/commit/bde7b1ee24a9ef77b0c1332a3d4700c8185dbef2))
* **psu:** add get_operating_mode query for CV/CC/off state ([#438](https://github.com/nominal-io/instro/issues/438)) ([9da5701](https://github.com/nominal-io/instro/commit/9da5701ba6cb2d53b4ae9a36567ae9a97048e077))


### Bug Fixes

* **labjack:** fix start and timeout inconsistencies ([#444](https://github.com/nominal-io/instro/issues/444)) ([5acbd4d](https://github.com/nominal-io/instro/commit/5acbd4dae16eb6902f7c696f241069473bc952c8))

## [1.13.0](https://github.com/nominal-io/instro/compare/instro-v1.12.0...instro-v1.13.0) (2026-08-24)


### Features

* **mcc:** typed channel support for mcc daqs ([#403](https://github.com/nominal-io/instro/issues/403)) ([df59d2f](https://github.com/nominal-io/instro/commit/df59d2f4173ff145dac003dc7f1544e669f201c4))
* **psu:** implement get_voltage_setpoint and get_current_setpoint for SimulatedPSU ([#421](https://github.com/nominal-io/instro/issues/421)) ([e6bfd57](https://github.com/nominal-io/instro/commit/e6bfd5730f0c2128176f91aa52477e1c7da6cc60))


### Bug Fixes

* **discover:** report 2 programmable channels for SiglentSPD3303 ([#407](https://github.com/nominal-io/instro/issues/407)) ([d69d000](https://github.com/nominal-io/instro/commit/d69d000747000103cd9152c9d1ff4e149878a31e))

## [1.12.0](https://github.com/nominal-io/instro/compare/instro-v1.11.0...instro-v1.12.0) (2026-08-21)


### Features

* **awg:** add sweep to Rigol DG1022Z driver ([#412](https://github.com/nominal-io/instro/issues/412)) ([bd18a1b](https://github.com/nominal-io/instro/commit/bd18a1b454cc91d7327808405c1700f2f811268a))

## [1.11.0](https://github.com/nominal-io/instro/compare/instro-v1.10.0...instro-v1.11.0) (2026-08-21)


### Features

* **awg:** add keysight 33500b awg driver ([#359](https://github.com/nominal-io/instro/issues/359)) ([4d36ade](https://github.com/nominal-io/instro/commit/4d36ade00313184e8aa202bd3a58e88cd3ec2393))
* **awg:** add sweep functions to AWG base ([#388](https://github.com/nominal-io/instro/issues/388)) ([2b6227a](https://github.com/nominal-io/instro/commit/2b6227ac07ff3ac6f2a1538a750a8b5fb65dc58e))
* **daq:** ni typed channel support ([#382](https://github.com/nominal-io/instro/issues/382)) ([8675855](https://github.com/nominal-io/instro/commit/867585557101deca2efc03c9b9d82ea038a95217))
* **eload:** json config-driven instrument creation ([#411](https://github.com/nominal-io/instro/issues/411)) ([d1da228](https://github.com/nominal-io/instro/commit/d1da228d2c280365c277f43b0bff22bdc5adb846))
* **modbus:** share one connection across multiple unit addresses ([#409](https://github.com/nominal-io/instro/issues/409)) ([765b9ea](https://github.com/nominal-io/instro/commit/765b9eac3c28e949ca5bd08d83e14340949d6105))
* **unstable:** add a shared CAN transport on TransportBase ([#396](https://github.com/nominal-io/instro/issues/396)) ([18da653](https://github.com/nominal-io/instro/commit/18da653ae41097b7f930e11d3ac3145d670a7691))


### Bug Fixes

* **ljm:** stop() stops the stream ([#413](https://github.com/nominal-io/instro/issues/413)) ([ec77591](https://github.com/nominal-io/instro/commit/ec77591977bf7335b29c82d6080a30ce107de88a))

## [1.10.0](https://github.com/nominal-io/instro/compare/instro-v1.9.1...instro-v1.10.0) (2026-08-13)


### Features

* **awg:** add burst to awg ([#367](https://github.com/nominal-io/instro/issues/367)) ([27fea81](https://github.com/nominal-io/instro/commit/27fea81239be095b97a8e54093a781c029263316))
* **dmm:** json config-driven instrument creation ([#387](https://github.com/nominal-io/instro/issues/387)) ([6b6789f](https://github.com/nominal-io/instro/commit/6b6789f31970d639755ce9b2377e7d928cf88239))
* **instrodaq:** unified read and write functions ([#303](https://github.com/nominal-io/instro/issues/303)) ([22abe49](https://github.com/nominal-io/instro/commit/22abe4997a126b7600c3be30b84411cdfa25db46))
* **lib:** transport base class that implements shared ownership of transport ([#336](https://github.com/nominal-io/instro/issues/336)) ([80841e0](https://github.com/nominal-io/instro/commit/80841e0d81f082edbf59e8ad910f27f05d63e60b))
* **psu:** implement get_voltage_setpoint()/get_current_setpoint() for SiglentSPD3303 ([#377](https://github.com/nominal-io/instro/issues/377)) ([653a6db](https://github.com/nominal-io/instro/commit/653a6dbd50958e4f2000556d43d1086b9f2b8f93))

## [1.9.1](https://github.com/nominal-io/instro/compare/instro-v1.9.0...instro-v1.9.1) (2026-08-10)


### Bug Fixes

* **awg:** change check_errors() from required to optional in awg ([#374](https://github.com/nominal-io/instro/issues/374)) ([753ecd5](https://github.com/nominal-io/instro/commit/753ecd55d64f9c7752126fb23e357c06e91f2f11))
* **awg:** move check_errors() into driver level instead of outer abstraction ([#381](https://github.com/nominal-io/instro/issues/381)) ([bc461b7](https://github.com/nominal-io/instro/commit/bc461b79f2e56e17a70cb7992a9bc557b85d752b))

## [1.9.0](https://github.com/nominal-io/instro/compare/instro-v1.8.0...instro-v1.9.0) (2026-08-07)


### Features

* **instrodaq:** add support for sw timed background daemon ([#325](https://github.com/nominal-io/instro/issues/325)) ([81f3784](https://github.com/nominal-io/instro/commit/81f37845e12eda260c55d71537e93221956fa17e))


### Bug Fixes

* **ljm:** expose stream buffer byte size configuration ([#366](https://github.com/nominal-io/instro/issues/366)) ([4cc6d14](https://github.com/nominal-io/instro/commit/4cc6d14977b1c3c8c42f17d22e79bd139df2953b))

## [1.8.0](https://github.com/nominal-io/instro/compare/instro-v1.7.0...instro-v1.8.0) (2026-08-06)


### Features

* **lib:** add VISA instrument discovery API, consolidate CLI onto it ([#341](https://github.com/nominal-io/instro/issues/341)) ([d922c0d](https://github.com/nominal-io/instro/commit/d922c0dcc30c43d6a522807ccc44cf62997ae12a))


### Bug Fixes

* **lib:** import exceptions from nominal.core ([#353](https://github.com/nominal-io/instro/issues/353)) ([e53edb2](https://github.com/nominal-io/instro/commit/e53edb2b2a5a71e8fbfab54a61aa0addb98e38c0)), closes [#352](https://github.com/nominal-io/instro/issues/352)

## [1.7.0](https://github.com/nominal-io/instro/compare/instro-v1.6.0...instro-v1.7.0) (2026-08-05)


### Features

* **awg:** add modulation to AWG ([#335](https://github.com/nominal-io/instro/issues/335)) ([9ea6bbd](https://github.com/nominal-io/instro/commit/9ea6bbd3548de24b809503e5adc4d2e0d1772aab))


### Bug Fixes

* **publishers:** fix BufferedPublisher retains its buffer after close ([#345](https://github.com/nominal-io/instro/issues/345)) ([fe2d160](https://github.com/nominal-io/instro/commit/fe2d1605c8fe47f9bb179a3ba23a3c0ed3503584))

## [1.6.0](https://github.com/nominal-io/instro/compare/instro-v1.5.0...instro-v1.6.0) (2026-08-04)


### Features

* add gen-examples to `fix` step in justfile, closing [#326](https://github.com/nominal-io/instro/issues/326) ([#327](https://github.com/nominal-io/instro/issues/327)) ([c9f992b](https://github.com/nominal-io/instro/commit/c9f992b3ebd13e3c402c7b6d81d65fbbb4b91fe8))
* add support for alicat mc flow controller and the concept of an instro flow controller. First pass. Aimed for future compatibility for different flow control types and different vendors but expect to adapt as new vendors supported. ([d897ee2](https://github.com/nominal-io/instro/commit/d897ee2188117aec6faad1dacadad8b67623e225))
* add support for alicat mc flow controller and the concept of an InstroFlowController ([#132](https://github.com/nominal-io/instro/issues/132)) ([d897ee2](https://github.com/nominal-io/instro/commit/d897ee2188117aec6faad1dacadad8b67623e225))
* **awg:** add Rigol-DG1022Z driver ([#307](https://github.com/nominal-io/instro/issues/307)) ([168be78](https://github.com/nominal-io/instro/commit/168be78a092cf7847410059137f925d7cb7ea2c9))
* **cli:** add scopes to idn map ([#330](https://github.com/nominal-io/instro/issues/330)) ([f44cf77](https://github.com/nominal-io/instro/commit/f44cf7710fb685bcd7f266e05fee5b4b9b6c4090))
* **dmm:** add Keysight 34461A Truevolt driver ([#263](https://github.com/nominal-io/instro/issues/263)) ([f00ff08](https://github.com/nominal-io/instro/commit/f00ff08bb44e4398dd92b4253f25e5bfd5a3c1cc))
* **psu:** add get_voltage_setpoint() and get_current_setpoint() to PSUDriverBase ([#308](https://github.com/nominal-io/instro/issues/308)) ([c487dcd](https://github.com/nominal-io/instro/commit/c487dcd512bb0d851932480c5740afe0f9f1d64a))
* **psu:** config-driven InstroPSU initialization from JSON and dict ([#131](https://github.com/nominal-io/instro/issues/131)) ([73c1415](https://github.com/nominal-io/instro/commit/73c1415bed3015ad86b72df471b8c3003c61cfb7))
* **psu:** implement get_voltage_setpoint()/get_current_setpoint() for RigolDP800 ([#314](https://github.com/nominal-io/instro/issues/314)) ([5ec23ed](https://github.com/nominal-io/instro/commit/5ec23edae3d5859462119505cc99a93da3ce417d))


### Bug Fixes

* **scope:** remove loop from scope check_errors() ([#340](https://github.com/nominal-io/instro/issues/340)) ([719aff4](https://github.com/nominal-io/instro/commit/719aff413d6cd5b48a0502cbccf980a10c6f99ba))

## [1.5.0](https://github.com/nominal-io/instro/compare/instro-v1.4.0...instro-v1.5.0) (2026-07-26)


### Features

* add espec gl controller environmental chamber driver ([#299](https://github.com/nominal-io/instro/issues/299)) ([6cfb658](https://github.com/nominal-io/instro/commit/6cfb65804b549b4410a57bf2f27ce8aed6c54eae))
* **awg:** adding AWGDriverBase and InstroAWG ([#159](https://github.com/nominal-io/instro/issues/159)) ([71baa7e](https://github.com/nominal-io/instro/commit/71baa7ed1aff6166510008500de58db8ce049f12))
* **opcua:** implement browse paths ([#161](https://github.com/nominal-io/instro/issues/161)) ([8b2ea1c](https://github.com/nominal-io/instro/commit/8b2ea1c976279ada509904255ae99d37b37d6e6b))
* **opcua:** support bytestring and guid node ids ([#162](https://github.com/nominal-io/instro/issues/162)) ([5365856](https://github.com/nominal-io/instro/commit/5365856f802fc587bc8cb9f49f65cc640de25a72))
* **scaling:** add inverse thermocouple scaling ([#294](https://github.com/nominal-io/instro/issues/294)) ([3e5078c](https://github.com/nominal-io/instro/commit/3e5078ca84272a4d748aeb423efb64dbbd087b41))
* **transports:** add composable ModbusDriver transport ([#295](https://github.com/nominal-io/instro/issues/295)) ([1eed6f6](https://github.com/nominal-io/instro/commit/1eed6f6eacf4ecbf625132fe16db283332c96ebf))


### Bug Fixes

* **daq:** standardize internal analog reads on lists ([#280](https://github.com/nominal-io/instro/issues/280)) ([efb9283](https://github.com/nominal-io/instro/commit/efb9283f4e3c92d0974b98128fbd6a08d4bc1a20))
* **nidaqmx:** validate digital port width ([#284](https://github.com/nominal-io/instro/issues/284)) ([980bc7d](https://github.com/nominal-io/instro/commit/980bc7dd3fe915ef338e77712ff9efaa7980f6c3))

## [1.4.0](https://github.com/nominal-io/instro/compare/instro-v1.3.0...instro-v1.4.0) (2026-07-13)


### Features

* **ci:** trigger claude review on [@claude](https://github.com/claude) review comments ([#271](https://github.com/nominal-io/instro/issues/271)) ([6a87ef9](https://github.com/nominal-io/instro/commit/6a87ef91920d58712e3f8c1ddb0480c17bc05f26))
* **dmm:** add simulated DMM driver and sim server ([#259](https://github.com/nominal-io/instro/issues/259)) ([9da8659](https://github.com/nominal-io/instro/commit/9da86596544db05de318d843eb1dc996f810e15d))
* **publishers:** shared publisher ([#250](https://github.com/nominal-io/instro/issues/250)) ([6c00e3e](https://github.com/nominal-io/instro/commit/6c00e3e41ae2f708f13bfbc190b82c260a047ea3))


### Bug Fixes

* **instrument:** remove flaky channel names test ([#268](https://github.com/nominal-io/instro/issues/268)) ([bb3b2e5](https://github.com/nominal-io/instro/commit/bb3b2e55204a668863f224d93fcd2b4d7dc15720))

## [1.3.0](https://github.com/nominal-io/instro/compare/instro-v1.2.0...instro-v1.3.0) (2026-07-08)


### Features

* **instrument:** add channel_names property ([#243](https://github.com/nominal-io/instro/issues/243)) ([6936ac8](https://github.com/nominal-io/instro/commit/6936ac8fd2c010b6036ab849bdefbeca7655891b))


### Bug Fixes

* close [#219](https://github.com/nominal-io/instro/issues/219) by adding additional rules for properly listing out available contrib drivers ([#230](https://github.com/nominal-io/instro/issues/230)) ([6f81dd0](https://github.com/nominal-io/instro/commit/6f81dd06131bfcd6e3008df8b0becfd444971793))

## [1.2.0](https://github.com/nominal-io/instro/compare/instro-v1.1.0...instro-v1.2.0) (2026-07-07)


### Features

* **dmm:** add Keithley 2750 DMM driver (unstable) ([#237](https://github.com/nominal-io/instro/issues/237)) ([ff01368](https://github.com/nominal-io/instro/commit/ff013685d879c6c8e2105d7c3048abf8d79e7121)), closes [#193](https://github.com/nominal-io/instro/issues/193)


### Bug Fixes

* use dark foreground in light mode ([#242](https://github.com/nominal-io/instro/issues/242)) ([fee81d5](https://github.com/nominal-io/instro/commit/fee81d5627af04097c92cc03cae6f464b79de740))

## [1.1.0](https://github.com/nominal-io/instro/compare/instro-v1.0.1...instro-v1.1.0) (2026-07-06)


### Features

* **cli:** add --version listing installed instro packages ([#228](https://github.com/nominal-io/instro/issues/228)) ([baea5fd](https://github.com/nominal-io/instro/commit/baea5fde6e4318c25164959562ae7cee948cd170))
* **cli:** report backend and interface coverage in discover ([#226](https://github.com/nominal-io/instro/issues/226)) ([abe1b1b](https://github.com/nominal-io/instro/commit/abe1b1be83932b2b8340b7963756ff879fe7b404))
* **publishers:** add jsonl format and deprecate the array-JSON writer ([#227](https://github.com/nominal-io/instro/issues/227)) ([ce5a1b9](https://github.com/nominal-io/instro/commit/ce5a1b96cc58e436842dd81563828e0a4bc766cf))
* rearrange README, add badges, and add unstable extra ([#207](https://github.com/nominal-io/instro/issues/207)) ([98c4103](https://github.com/nominal-io/instro/commit/98c4103614ec213a4353dcb1f8024fd5dc33bdb5))


### Bug Fixes

* close [#218](https://github.com/nominal-io/instro/issues/218) by simplifying scope.mdx language ([#224](https://github.com/nominal-io/instro/issues/224)) ([e85e173](https://github.com/nominal-io/instro/commit/e85e173637c24ffd013a56061d882edb1dba03b0))

## [1.0.1](https://github.com/nominal-io/instro/compare/instro-v1.0.0...instro-v1.0.1) (2026-07-02)


### Bug Fixes

* **visa:** quiet pyvisa-py fallback on the healthy path ([#192](https://github.com/nominal-io/instro/issues/192)) ([e3c675d](https://github.com/nominal-io/instro/commit/e3c675d6ce8d7f47c22b4d4603738d12e27a5404))

## [1.0.0](https://github.com/nominal-io/instro/compare/instro-v0.14.0...instro-v1.0.0) (2026-07-02)


### Miscellaneous

* release main ([#198](https://github.com/nominal-io/instro/issues/198)) ([c12e274](https://github.com/nominal-io/instro/commit/c12e2744537241be228ba49312ab3f4c9be16c61))

## [0.14.0](https://github.com/nominal-io/instro/compare/instro-v0.13.0...instro-v0.14.0) (2026-06-30)


### ⚠ BREAKING CHANGES

* **scope:** graduate InstroScope from instro-unstable to core ([#167](https://github.com/nominal-io/instro/issues/167))

### Features

* **ethernetip:** graduate EtherNet/IP out of unstable into a dedicated package ([#178](https://github.com/nominal-io/instro/issues/178)) ([4f716e4](https://github.com/nominal-io/instro/commit/4f716e4e8e3b56fa0cfa4543732bd306f068cea5))
* **psu:** add support for matrix WPS300s [closes [#124](https://github.com/nominal-io/instro/issues/124)] ([#125](https://github.com/nominal-io/instro/issues/125)) ([5e84286](https://github.com/nominal-io/instro/commit/5e84286596b1c52a5f6130b5bb752453beac79be))
* **scope:** graduate InstroScope from instro-unstable to core ([#167](https://github.com/nominal-io/instro/issues/167)) ([787a8ba](https://github.com/nominal-io/instro/commit/787a8bad9a566f25bb161ee5b34c6dc90eab520f))


### Bug Fixes

* **ethernetip:** kill cpppo simulator process tree on test teardown ([#174](https://github.com/nominal-io/instro/issues/174)) ([f9e00e8](https://github.com/nominal-io/instro/commit/f9e00e849956a619ab69fd1acfe5dcb7845f9125))

## [0.13.0](https://github.com/nominal-io/instro/compare/instro-v0.12.1...instro-v0.13.0) (2026-06-25)


### ⚠ BREAKING CHANGES

* 149 bug documentation for get channel does not match behavior ([#151](https://github.com/nominal-io/instro/issues/151))

### Features

* **cli:** add instro discover command ([#99](https://github.com/nominal-io/instro/issues/99)) ([699648c](https://github.com/nominal-io/instro/commit/699648cf66e87f3d3c7c1122d1004c89fffb43c2))
* **instrument:** auto-prepend instrument name in get_channel ([#152](https://github.com/nominal-io/instro/issues/152)) ([e807209](https://github.com/nominal-io/instro/commit/e807209caccc5d28e55be69169c68f58db22984c)), closes [#147](https://github.com/nominal-io/instro/issues/147)


### Bug Fixes

* 149 bug documentation for get channel does not match behavior ([#151](https://github.com/nominal-io/instro/issues/151)) ([f4f3966](https://github.com/nominal-io/instro/commit/f4f396686fab9b437143730954d0638d28dbbb6d))
* closes [#149](https://github.com/nominal-io/instro/issues/149). First, updates documentation about timeout behavior. ([f4f3966](https://github.com/nominal-io/instro/commit/f4f396686fab9b437143730954d0638d28dbbb6d))
* **transports:** disable Nagle on raw TCP sockets for pyvisa-py ([#157](https://github.com/nominal-io/instro/issues/157)) ([e1ce26a](https://github.com/nominal-io/instro/commit/e1ce26a01384d940d8e7dda84c54f293311cf72d))

## [0.12.1](https://github.com/nominal-io/instro/compare/instro-v0.12.0...instro-v0.12.1) (2026-06-24)


### Bug Fixes

* **dmm:** apply Agilent34401A manual range without requiring set_digits ([#148](https://github.com/nominal-io/instro/issues/148)) ([563aabb](https://github.com/nominal-io/instro/commit/563aabbd366e60ceafc63e44a35c3aab588d3170))
* **dmm:** record measurement function only after driver accepts it ([#146](https://github.com/nominal-io/instro/issues/146)) ([d720cf1](https://github.com/nominal-io/instro/commit/d720cf146aa2f7edb52c58a64a6ac7d67247c67b))
* **ethernetip:** disable cpppo UDP in simulator tests ([#137](https://github.com/nominal-io/instro/issues/137)) ([4048fbf](https://github.com/nominal-io/instro/commit/4048fbf42889332b0fe8ebe4d75a6ca7445887c9))
* **ethernetip:** remove strings from Python EIP surface ([#128](https://github.com/nominal-io/instro/issues/128)) ([c133d81](https://github.com/nominal-io/instro/commit/c133d814a66b68775fb5a05114cf1ccac22aa466))
* **visa:** catch pyvisa errors so [@ivi](https://github.com/ivi) to [@py](https://github.com/py) fallback fires correctly ([#136](https://github.com/nominal-io/instro/issues/136)) ([9329df6](https://github.com/nominal-io/instro/commit/9329df6f48d92f196ce205a0e07f9bf0f3df21d0))

## [0.12.0](https://github.com/nominal-io/instro/compare/instro-v0.11.0...instro-v0.12.0) (2026-06-22)


### Features

* **ethernetip:** reconnect after transient failures ([#100](https://github.com/nominal-io/instro/issues/100)) ([e9a35da](https://github.com/nominal-io/instro/commit/e9a35da96e619719cad008ee591d6be250343cbd))
* **visa:** default to [@ivi](https://github.com/ivi) backend, fall back to [@py](https://github.com/py) ([#130](https://github.com/nominal-io/instro/issues/130)) ([61a2166](https://github.com/nominal-io/instro/commit/61a21664053cb5d81e1fee0df03817bfe83f056a))

## [0.11.0](https://github.com/nominal-io/instro/compare/instro-v0.10.0...instro-v0.11.0) (2026-06-17)


### ⚠ BREAKING CHANGES

* **psu:** update bk 914X with OVP, OCP, and remote sense ([#93](https://github.com/nominal-io/instro/issues/93))
* **psu:** remove default channel selection from psu drivers ([#106](https://github.com/nominal-io/instro/issues/106))

### Features

* **psu:** add OVP, OCP, remote sense to bk 9115 ([#94](https://github.com/nominal-io/instro/issues/94)) ([783f753](https://github.com/nominal-io/instro/commit/783f753501c541a9b6caa4952371d6d194ae573f))
* **psu:** add Rigol DP800 ovp, ocp, and remote sense ([#114](https://github.com/nominal-io/instro/issues/114)) ([d1f1587](https://github.com/nominal-io/instro/commit/d1f15875f91f896e1cecf86a520ba68073b5ba50))
* **psu:** update bk 914X with OVP, OCP, and remote sense ([#93](https://github.com/nominal-io/instro/issues/93)) ([df0e28f](https://github.com/nominal-io/instro/commit/df0e28f84aa8ad88f58b0a9e02c8e3f7efe4bcaf))
* **psu:** update tdk genesys with ovp, ocp, remote sense ([#104](https://github.com/nominal-io/instro/issues/104)) ([1bd22a0](https://github.com/nominal-io/instro/commit/1bd22a0d7e8eb9083971c13bb8d1d05b723839da))


### Bug Fixes

* **build:** resolve Git Bash for just recipes on Windows ([#110](https://github.com/nominal-io/instro/issues/110)) ([8c8ae6b](https://github.com/nominal-io/instro/commit/8c8ae6b91659555d8b07447cff486b3f9f7d04c9))
* **daq:** guard NI fetch_analog against fetch before start() ([#116](https://github.com/nominal-io/instro/issues/116)) ([2e2f4bc](https://github.com/nominal-io/instro/commit/2e2f4bce22928e7ce1be04741e5995c79b6bf50f))
* **daq:** make close() tolerant of double-close and failed open ([#108](https://github.com/nominal-io/instro/issues/108)) ([5474c98](https://github.com/nominal-io/instro/commit/5474c982044106fd91f9b000fb9bdcef6812c4a7))
* **daq:** mcc fetch path integrity fix ([#113](https://github.com/nominal-io/instro/issues/113)) ([aa68289](https://github.com/nominal-io/instro/commit/aa682895959804b506efa99a3b1571d757f050e3))
* **daq:** raise clear error when DAQ methods are called before open() ([#97](https://github.com/nominal-io/instro/issues/97)) ([9f9ed5d](https://github.com/nominal-io/instro/commit/9f9ed5dd496f632440d3d71e225350bd544b571a))
* **lib:** bundle every pyvisa-py backend for clean-install VISA support ([#103](https://github.com/nominal-io/instro/issues/103)) ([60604dc](https://github.com/nominal-io/instro/commit/60604dc79de9802c5d40720d8d0265ba85e4cac0))
* **psu:** remove default channel selection from psu drivers ([#106](https://github.com/nominal-io/instro/issues/106)) ([45c6423](https://github.com/nominal-io/instro/commit/45c6423f8b86cdb7f2c5dad165a6d18b8d6c1a00))

## [0.10.0](https://github.com/nominal-io/instro/compare/instro-v0.9.0...instro-v0.10.0) (2026-06-12)


### ⚠ BREAKING CHANGES

* **psu:** support simulated protection and sense ([#47](https://github.com/nominal-io/instro/issues/47))
* **psu:** add tui for sim and refactor command set for ovp ocp and remote sense ([#30](https://github.com/nominal-io/instro/issues/30))

### Features

* **ethernetip:** batch reads ([#68](https://github.com/nominal-io/instro/issues/68)) ([0afb900](https://github.com/nominal-io/instro/commit/0afb900ad01c752397ecbf23ea1012370658fc77))
* **psu:** add tui for sim and refactor command set for ovp ocp and remote sense ([#30](https://github.com/nominal-io/instro/issues/30)) ([16f89b2](https://github.com/nominal-io/instro/commit/16f89b25b0f6086fb3c988a13a9081bade5dae45))
* **psu:** support simulated protection and sense ([#47](https://github.com/nominal-io/instro/issues/47)) ([0ad4cf0](https://github.com/nominal-io/instro/commit/0ad4cf0baef6d9d994e9303668e0f5bc97d3941f))


### Bug Fixes

* **test:** bind ephemeral port in simulated PSU socket test ([#98](https://github.com/nominal-io/instro/issues/98)) ([0658721](https://github.com/nominal-io/instro/commit/06587213f5d2cd1ae7f5505d54a9d8e01b3168ff))

## [0.9.0](https://github.com/nominal-io/instro/compare/instro-v0.8.0...instro-v0.9.0) (2026-06-10)


### ⚠ BREAKING CHANGES

* **daq:** decouple acquisition start from the daemon thread ([#62](https://github.com/nominal-io/instro/issues/62))
* **daq:** make driver channel/timing state private and read-only ([#56](https://github.com/nominal-io/instro/issues/56))

### Features

* **daq:** make driver channel/timing state private and read-only ([#56](https://github.com/nominal-io/instro/issues/56)) ([c34cf0d](https://github.com/nominal-io/instro/commit/c34cf0d9508db3d73db1c8f537fb41f6763a0616))
* **psu:** add Keysight E36100 support ([#48](https://github.com/nominal-io/instro/issues/48)) ([417035e](https://github.com/nominal-io/instro/commit/417035eb3b688b4058d42ea3a46f86c90acbbf66))
* **psu:** update Siglent SPD3303X driver and tests ([#55](https://github.com/nominal-io/instro/issues/55)) ([a07f0f3](https://github.com/nominal-io/instro/commit/a07f0f3515c863101db6059eb82a65d9c6bccfba))
* **scope:** add hardware-validated Siglent SDS1104X-E driver ([#74](https://github.com/nominal-io/instro/issues/74)) ([b572a87](https://github.com/nominal-io/instro/commit/b572a876efc7b3d80e0b4eac18d4f8721fbd2171))


### Bug Fixes

* **daq:** stop kwarg crash and samples_per_channel=0 below 10 Hz ([#83](https://github.com/nominal-io/instro/issues/83)) ([6539284](https://github.com/nominal-io/instro/commit/65392845794060a0edd0aafaac59035f6ea6b513))
* **dmm:** accept the Keithley 2400 signed +0 no-error reply ([#85](https://github.com/nominal-io/instro/issues/85)) ([2af65da](https://github.com/nominal-io/instro/commit/2af65dace4e7441d5dcc76421e768007b7e8be4c))
* **lib,daq:** make Instrument start/stop/start restartable ([#81](https://github.com/nominal-io/instro/issues/81)) ([eb60201](https://github.com/nominal-io/instro/commit/eb60201b7738e3158386bca13f6bd4f5e7f1afb8))
* **lib:** stop closing the shared pyvisa ResourceManager in VisaDriver ([#79](https://github.com/nominal-io/instro/issues/79)) ([1865d61](https://github.com/nominal-io/instro/commit/1865d6172ef8c5fc951bddb1dd13ca9e60ebc929))


### Miscellaneous

* **daq:** decouple acquisition start from the daemon thread ([#62](https://github.com/nominal-io/instro/issues/62)) ([52c9f8b](https://github.com/nominal-io/instro/commit/52c9f8b19d6b2220f1bf78201a026256cdd7956d))

## [0.8.0](https://github.com/nominal-io/instro/compare/instro-v0.7.0...instro-v0.8.0) (2026-06-02)


### ⚠ BREAKING CHANGES

* **daq:** split digital line and port configuration into separate methods ([#36](https://github.com/nominal-io/instro/issues/36))
* **daq:** require fully-qualified NI physical channel names ([#41](https://github.com/nominal-io/instro/issues/41))
* **daq:** remove InstroDAQFacade; driver owns channel/timing state ([#19](https://github.com/nominal-io/instro/issues/19))

### Features

* **daq:** implement digital port read/write for NI and Keysight drivers ([#50](https://github.com/nominal-io/instro/issues/50)) ([3150ae0](https://github.com/nominal-io/instro/commit/3150ae09a84f6b75b5800b128309173b65ca667b))
* **daq:** require fully-qualified NI physical channel names ([#41](https://github.com/nominal-io/instro/issues/41)) ([a9dbdfd](https://github.com/nominal-io/instro/commit/a9dbdfd481dca8424da4e892d28986acce024d87))
* **psu:** add ovp, ocp, and remote sense method signatures ([#31](https://github.com/nominal-io/instro/issues/31)) ([ecd4071](https://github.com/nominal-io/instro/commit/ecd40718ec00227deb2b619d5d2fea0f01ea15fd))


### Bug Fixes

* **psu:** expect "+0" from TDK Lambda SYST:ERR? response ([#54](https://github.com/nominal-io/instro/issues/54)) ([5f9e4a9](https://github.com/nominal-io/instro/commit/5f9e4a942c46b63895a218826eb5df46b4b91a59))
* **tests:** add tests/__init__.py so pyaardvark's bundled tests package stops shadowing ([#44](https://github.com/nominal-io/instro/issues/44)) ([d755f95](https://github.com/nominal-io/instro/commit/d755f95fcdf906fcb89cd41d1888a49ada2d45c1))


### Miscellaneous

* **daq:** remove InstroDAQFacade; driver owns channel/timing state ([#19](https://github.com/nominal-io/instro/issues/19)) ([cd43847](https://github.com/nominal-io/instro/commit/cd43847904a492b83cc3c2f8da97e356a06e9435))
* **daq:** split digital line and port configuration into separate methods ([#36](https://github.com/nominal-io/instro/issues/36)) ([52c8c44](https://github.com/nominal-io/instro/commit/52c8c44e2981aae9610606309c411a9b44c4094c))

## 0.7.0 (2026-05-27)


### Features

* add PyPI project URLs ([#18](https://github.com/nominal-io/instro/issues/18)) ([5ffe6cf](https://github.com/nominal-io/instro/commit/5ffe6cfa8aec92504c9c4c2af91c33a5d7c3d26f))

## 0.6.0 (2026-05-01)


### Features

* add CD workflow to publish instro-unstable to GemFury (#167) (b210ccd)
* add core logging capabilities (#148) (98c7c05)
* add experimental workspace package for in-development features (#154) (e1a4b82)
* add mccdaq driver (#82) (c6acfee)
* add instro-unstable package alongside experimental (#165) (e57c218)
* **ethernetip:** add experimental rust bindings (#164) (6ec03b0)
* **modbus:** add config types foundation for InstroModbus (#155) (0aab181)
* **modbus:** add config validation for swaps, scale, and overlaps (#157) (2c5d86b)
* **modbus:** add InstroModbus core read/write (#156) (97a18f7)
* **modbus:** add read groups, bitmap extraction, background polling (#159) (8ddc7a0)
* **modbus:** add write safety — value maps, limits, type checking (#158) (1cf0301)
* **scope:** add Keysight 1200X oscilloscope driver (#175) (34bfb2e)
* **scope:** add InstroScope instrument class (#172) (5e21937)
* **scope:** add oscilloscope types and driver base classes (#171) (ce666f2)
* **scope:** add scope public API and driver discovery (#173) (502b259)
* **scope:** add Tektronix 2 Series MSO driver (#174) (855a61e)
* use absolute timestamps for fetch waveform data (#187) (ddced95)


### Bug Fixes

* add actions read permission (#153) (dc696eb)
* **dmm:** don't start reading from DMM if not fully configured (#145) (e56db93)

## 0.5.2 (2026-03-20)


### Bug Fixes

* **daq:** fix DAQ data integrity due to poor timestamp algorithm (#134) (db67690)

## 0.5.1 (2026-02-23)


### Features

* adding relay for the keysight_34980a (#114) (0f25773)
* reduce NominalConnectPublisher import path (#120) (d6ca816)


### Bug Fixes

* **dmm:** fix InstroDMM daemon not starting (#93) (51cadee)

* **daq:** raise exceptions with verbose messages instead of failing silently, including for unconfigured channels in write_digital_line() (#118) (ce6cf81)
* **daq:** support multiple channels with same physical channel (#87) (aa069b6)
* **keysight:** correct logic polarity comparison in digital channel config (#116) (976800b)

## 0.5.0 (2026-02-04)


### Features

* add InstroDMM (#88) (ae04ad8)

## 0.4.0 (2025-12-19)


### Features

* Handle bad network conditions by writing to fallback file (#66) (b7c3e4c)
* add .avro file logging capabilities (#70) (7b0c9a9)
* add package name and version tag to measurements/commands(#74) (d2e018a)
* add support for terminal config in InstroDAQ (#62) (f92a712)
* add configuration selection for visa backends (#63) (ab3051e)
* data access from main thread to background daemons (#68) (0a04d6f)
* software timed analog output for daq (#72) (1a5f443)


### Bug Fixes

* labjack STREAM_ACTIVE and segfault (#77) (c9b7551)
* prevent nominal core publisher from raising rust runtime error on exit (#76) (510decb)
* remove analog input channels to avoid multiple channels with same physical channel (#65) (5d5ed50)
* nominaldaq loop rate lies when background enable is false (#75) (ca48db6)

### Documentation

* add example and reference documentation (#56) (6f7d307)

## 0.3.0 (2025-11-20)


### Features

* daq scaling support (#57) (9f78251)

## 0.2.0 (2025-11-05)


### Features

* i2c (#33) (d61c69f)
* interface for drivers to HAL (#48) (02ecafe)
* public abilities to define background daemon functions (#50) (36a155d)
* unifying the instrument, driver, data_handler and factory patterns across HALs (#45) (a8c720f)


### Bug Fixes

* docstrings (#51) (5427abc)

## 0.1.0 (2025-10-15)


### Features

* add just build command (#37) (1a7454e)
* allow IDN match for "BK PRECISION" (#34) (0632d53)
* overhaul devx (89b95a5)
* packaging restructure for extensibility (#35) (0027400)
* poetry -&gt; uv (4ac7738)
* psu registry/discovery without factory (#23) (e91c383)


### Bug Fixes

* documentation & typing cleanup (#26) (4a77f1e)
* rigol caps (#28) (3674f6a)
* small typos (cc9ee8f)
* small typos (fea0ab5)
* sort imports (#27) (df21199)
* use global logger in scpi sim (8eda021)
* use global logger in scpi sim (ad8f96f)
