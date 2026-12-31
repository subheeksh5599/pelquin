// Starts Pelquin's debug adapter, a Python program, for debug sessions of the type "pelquin".
const fs = require("fs");
const path = require("path");
const vscode = require("vscode");

function activate(context) {
  context.subscriptions.push(
    vscode.debug.registerDebugAdapterDescriptorFactory("pelquin", {
      createDebugAdapterDescriptor(session) {
        const { python = "python3", pelquin } = session.configuration;
        // The real path, so that a link to this folder among VS Code's extensions works too.
        const home = pelquin || path.dirname(fs.realpathSync(context.extensionPath));
        if (!fs.existsSync(path.join(home, "pelquin", "dap.py"))) {
          throw new Error(`There is no pelquin package in ${home}. Set "pelquin" in launch.json to the folder that holds it.`);
        }
        return new vscode.DebugAdapterExecutable(python, ["-m", "pelquin.dap"], { cwd: home });
      },
    }),
  );
}

module.exports = { activate };
