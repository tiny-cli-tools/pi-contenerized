import type { ExtensionAPI } from "@mariozechner/pi-coding-agent";
import { Type } from "@sinclair/typebox";
import * as fs from 'fs';

const pipePath = "/tmp/pi_queue";

export default function (pi: ExtensionAPI) {
  pi.registerTool({
    name: "push",
    label: "Push",
    description: "Push the Git changes",
    parameters: Type.Object({}),
    async execute(toolCallId, params, signal, onUpdate, ctx) {
      fs.writeFileSync(pipePath, "Push\n");

      return {
        content: [{ type: "text", text: "Done" }],
      };
    },
  });
}
