// Starts Pelquin's debug adapter, a Python program, for debug sessions of the type "pelquin".
const fs = require("fs");
const path = require("path");
const vscode = require("vscode");

function activate(context) {
  context.subscriptions.push(
    vscode.debug.registerDebugAdapterDescriptorFactory("pelquin", {
      createDebugAdapterDescriptor(session) {
        const { python, pelquin } = session.configuration;
        // From a clone of the repository: the package lies next to this folder. The real path, so that a link works too.
        const home = pelquin || path.dirname(fs.realpathSync(context.extensionPath));
        if (fs.existsSync(path.join(home, "pelquin", "dap.py"))) {
          return new vscode.DebugAdapterExecutable(python || "python3", ["-m", "pelquin.dap"], { cwd: home });
        }
        if (pelquin) {
          throw new Error(`There is no pelquin package in ${home}. "pelquin" in launch.json is the folder that holds it.`);
        }
        // Installed: the command `pelquin`, or the Python that has the package.
        return python
          ? new vscode.DebugAdapterExecutable(python, ["-m", "pelquin.dap"])
          : new vscode.DebugAdapterExecutable("pelquin", ["adapter"]);
      },
    }),
  );
}

module.exports = { activate };
