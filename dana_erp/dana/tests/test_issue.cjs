const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const app = path.resolve(__dirname, "../..");
const scriptPath = path.join(app, "public/js/issue.js");
const script = fs.existsSync(scriptPath)
	? fs.readFileSync(scriptPath, "utf8")
	: require("../../fixtures/client_script.json").find(({ name }) => name === "Issue-Form").script;

function loadIssueForm({ siteScript, doctypeLayout } = {}) {
	const handlers = [];
	const inserts = [];
	const calls = [];
	const messages = [];
	let dialog;
	const context = vm.createContext({
		__: (string) => string,
		frappe: {
			boot: { dana_retained_client_scripts: siteScript ? ["Issue-Form"] : [] },
			flags: {},
			ui: {
				form: {
					on(doctype, events) {
						assert.equal(doctype, "Issue");
						handlers.push(events.refresh);
					},
				},
				Dialog: class {
					constructor(options) {
						// Model Frappe's get_values gate before the primary action.
						dialog = (values) => {
							const missing = options.fields.filter((df) => df.reqd && !values[df.fieldname]);
							if (missing.length) {
								messages.push(...missing.map((df) => df.label));
								return;
							}
							return options.primary_action(values);
						};
					}
					show() {}
					hide() {}
				},
			},
			db: {
				async insert(doc) {
					inserts.push({ ...doc });
					return { name: "PROJ-0001" };
				},
			},
			call(options) {
				calls.push({ method: options.method, name: options.args.name, type: options.type });
			},
		},
	});

	function openForm(layout) {
		const actions = [];
		const frm = {
			doc: { name: "ISS-0001" },
			doctype_layout: layout,
			add_custom_button(label, callback) {
				actions.push({ label, callback });
			},
		};
		vm.runInContext(script, context);
		if (siteScript === "enabled" && !layout) {
			vm.runInContext(`frappe.ui.form.on("Issue", {
				refresh(frm) {
					frm.add_custom_button("Site template action", () => {});
				},
			});`, context);
		}
		for (const refresh of handlers) refresh(frm);
		return actions;
	}

	const actions = openForm(doctypeLayout);
	return {
		handlers, actions, inserts, calls, messages, openForm,
		async submit(values) {
			assert.equal(actions.length, 1);
			assert.equal(actions[0].label, "Create Tasks from Template");
			actions[0].callback();
			await dialog(values);
		},
	};
}

test("blank Project Template is reported before inserting a Project", async () => {
	const form = loadIssueForm();
	await form.submit({});
	assert.deepEqual(form.inserts, []);
	assert.deepEqual(form.messages, ["Project Template"]);
	assert.deepEqual(form.calls, []);
});

test("the selected template inserts one linked Project and invokes the link callback once", async () => {
	const form = loadIssueForm();
	assert.equal(form.handlers.length, 1);
	await form.submit({ project_template: "Template A" });
	assert.deepEqual(form.inserts, [{
		doctype: "Project",
		project_name: "ISS-0001",
		project_template: "Template A",
		issue: "ISS-0001",
	}]);
	assert.deepEqual(form.calls, [{
		method: "dana.api.set_task_link",
		name: "ISS-0001",
		type: "GET",
	}]);
});

test("the enabled site script supplies the only handler and action", () => {
	const { handlers, actions } = loadIssueForm({ siteScript: "enabled" });
	assert.equal(handlers.length, 1);
	assert.deepEqual(actions.map(({ label }) => label), ["Site template action"]);
});

test("a disabled site script leaves the Issue action disabled", () => {
	const { handlers, actions } = loadIssueForm({ siteScript: "disabled" });
	assert.equal(handlers.length, 0);
	assert.deepEqual(actions, []);
});

test("an Issue using a custom DocType Layout does not get the default action", () => {
	const { actions } = loadIssueForm({ doctypeLayout: {} });
	assert.deepEqual(actions, []);
});

test("opening a custom layout before the standard Issue registers one handler in Desk", () => {
	const form = loadIssueForm({ doctypeLayout: {} });
	assert.deepEqual(form.actions, []);

	const standardActions = form.openForm();
	assert.equal(form.handlers.length, 1);
	assert.deepEqual(standardActions.map(({ label }) => label), ["Create Tasks from Template"]);
});
