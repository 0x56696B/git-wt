/**
 * `/git-wt`: asks for the missing arguments, then runs `git-wt`. All workspace logic lives in `git-wt`.
 * Not named `/worktree`: omp reserves that name as an alias of its built-in `/wt` and skips the extension command.
 */
import * as os from "node:os";
import type { ExtensionAPI, ExtensionCommandContext } from "@oh-my-pi/pi-coding-agent";

type Job = "init" | "task" | "review";
type UI = ExtensionCommandContext["ui"];

const JOBS: Record<string, Job> = {
	"New project or add repos (init)": "init",
	"New task (task)": "task",
	"Review a pull request (review)": "review",
};
const TASK_TYPES = ["BUG", "STORY", "ISSUE", "POC", "RESEARCH", "CHORE"];
/** `scheme://…` or `host:path`. Any other last word of `git-wt init` is the workspace path. */
const REPO_URL = /^([a-z][a-z0-9+.-]*:\/\/.+|[^/:]+:.+)$/i;

const words = (text: string | undefined) => text?.split(/\s+/).filter(Boolean) ?? [];

/** `pi.exec` runs without a shell, so `~` has to be expanded here. */
const expandHome = (path: string) => (path === "~" || path.startsWith("~/") ? os.homedir() + path.slice(1) : path);

/** Trimmed answer; undefined when the dialog is dismissed or left blank. */
const ask = async (ui: UI, title: string, placeholder?: string) =>
	(await ui.input(title, placeholder))?.trim() || undefined;

/** Completes the arguments of one job. Undefined means a question was cancelled. */
async function complete(job: Job, given: string[], ui: UI): Promise<string[] | undefined> {
	if (job === "init") {
		const line = given.length ? given : words(await ui.input("Repo URLs (space-separated)"));
		const last = line.at(-1);
		if (!last) return;
		if (line.length > 1 && !REPO_URL.test(last)) return [...line.slice(0, -1), expandHome(last)];
		const path = await ui.input("Workspace path (blank = default)");
		// Dismissed cancels; blank passes no path argument at all.
		if (path === undefined) return;
		return path.trim() ? [...line, expandHome(path.trim())] : line;
	}
	if (job === "task") {
		const type = given[0] ?? (await ui.select("Task type", TASK_TYPES));
		if (!type) return;
		const number = given[1] ?? (await ask(ui, "Ticket number (00000 if none)", "00000"));
		if (!number) return;
		const slug = given[2] ?? (await ask(ui, "Slug", "add-login"));
		if (!slug) return;
		return [type, number, slug, ...given.slice(3)];
	}
	const target = given.length ? given : words(await ui.input("PR link or repo"));
	if (!target.length) return;
	if (target.length > 1 || /^https?:\/\//i.test(target[0])) return target;
	const branch = await ask(ui, "Source branch");
	return branch ? [target[0], branch] : undefined;
}

export default function worktree(pi: ExtensionAPI) {
	pi.registerCommand("git-wt", {
		description: "Set up a git-wt workspace: init, task, review",
		handler: async (args, ctx) => {
			const { ui, cwd } = ctx;
			if (!ctx.hasUI) return ui.notify("/git-wt needs an interactive session.", "error");
			// A missing binary makes `exec` reject instead of returning an exit code.
			const installed = await pi.exec("git-wt", ["--version"], { cwd }).then(
				result => result.code === 0,
				() => false,
			);
			if (!installed) return ui.notify("git-wt is not installed or not on PATH. Nothing changed.", "error");

			const given = words(args);
			// Keep `--root <root>` out of the positional arguments.
			const rootAt = given.indexOf("--root");
			const rootFlag = rootAt < 0 ? [] : given.splice(rootAt, 2).map(expandHome);

			let job = Object.values(JOBS).find(name => name === given[0]);
			if (job) given.shift();
			else {
				const label = await ui.select("git-wt job", Object.keys(JOBS));
				if (!label) return ui.notify("Cancelled", "info");
				job = JOBS[label];
			}

			const argv = await complete(job, given, ui);
			if (!argv) return ui.notify("Cancelled", "info");

			const { code, stdout, stderr } = await pi.exec("git-wt", [job, ...argv, ...rootFlag], { cwd });
			const output = [stdout.trimEnd(), stderr.trimEnd()].filter(Boolean).join("\n");
			if (code === 0) return ui.notify(output || `git-wt ${job} finished.`, "info");
			ui.notify(`git-wt ${job} failed (exit ${code}).\n${output}`.trimEnd(), "error");
		},
	});
}
