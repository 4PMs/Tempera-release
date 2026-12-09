// Capture-only Android bridge used by the approved training emulator flow.
// It intentionally offers no tap, input, shell, WebView, or arbitrary-device API.
import { _android as android } from "playwright";
import path from "node:path";

const args = process.argv.slice(2);
const value = (name) => args[args.indexOf(name) + 1];
const serial = value("--serial");
const output = value("--output");
const adbHost = value("--adb-host") || "127.0.0.1";
const rawAdbPort = value("--adb-port") || "5037";
const adbPort = Number.parseInt(rawAdbPort, 10);
if (!/^emulator-[0-9]+$/.test(serial || "") || !output || !path.isAbsolute(output)
  || !/^[A-Za-z0-9.-]+$/.test(adbHost)
  || !Number.isInteger(adbPort) || adbPort < 1 || adbPort > 65535) {
  process.exitCode = 2;
} else {
  try {
    const devices = await android.devices({ host: adbHost, port: adbPort });
    const device = devices.find((item) => item.serial() === serial);
    if (!device) {
      process.exitCode = 3;
    } else {
      try {
        await device.screenshot({ path: output });
      } finally {
        await device.close();
      }
    }
  } catch {
    // Missing or inaccessible ADB is represented as an unavailable capture
    // by the Python bridge; diagnostic output stays out of Run artifacts.
    process.exitCode = 4;
  }
}
