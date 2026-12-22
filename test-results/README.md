# Test results

[Hardware and boot comparison](../docs/compatibility.md) · [Experiments by version](../docs/field-notes.md) · [Live CI results](https://github.com/TahsinFaiyaz30/CSRUSBFixup/actions/workflows/build.yml)

The hardware results cover one CSR8510 A10 clone. In the two 0.3.5 warm starts, one passed and one failed. The recovered session does not count as another successful boot. No cold boot or sleep/wake claim is supported.

The portable test suites use generated inputs. The Intel macOS workflow also checks the kext and simulated USB behavior. The signed daemon suite requires the original macOS build. See [how to run checks](../CONTRIBUTING.md#checks).

Only redacted results belong here. Keep private material under the ignored local `raw/` directory and review staged files before committing.
