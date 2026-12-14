frappe.ui.form.on("Service Ticket", {
	category(frm) {
		frm.set_value("sub_category", "");
	},
	refresh(frm) {
		frm._previous_status = frm.doc.status;
		setup_comment_media(frm);
		show_system_times(frm);
		if (!frm.is_new()) {
			frm.add_custom_button(__("Create Service Job"), () => {
				frm.call("create_service_job").then((r) => {
					if (r.message) frappe.set_route("Form", "Service Job", r.message);
				});
			});
			if (
				[
					"Open",
					"Assigned",
					"Remote Support",
					"Onsite Required",
					"Scheduled",
					"Awaiting Customer",
					"Awaiting Parts",
					"Work In Progress",
					"Resolved",
				].includes(frm.doc.status)
			) {
				frm.add_custom_button(__("Re-evaluate Coverage"), () =>
					frm.call("reevaluate_coverage").then(() => frm.refresh())
				);
			}
			if (frm.doc.status === "Resolved") {
				frm.add_custom_button(__("Create Knowledge Article"), () => {
					frm.call("create_knowledge_article").then((r) => {
						if (r.message) frappe.set_route("Form", "ITSM Knowledge Article", r.message);
					});
				});
			}
			if (frm.doc.ticket_type === "Incident") {
				frm.add_custom_button(
					__("Create Problem"),
					() => {
						frm.call("create_problem").then((r) => {
							if (r.message) frappe.set_route("Form", "ITSM Problem", r.message);
						});
					},
					__("ITSM")
				);
				frm.add_custom_button(
					__("Declare Major Incident"),
					() => {
						frm.call("declare_major_incident").then((r) => {
							if (r.message) frappe.set_route("Form", "Major Incident", r.message);
						});
					},
					__("ITSM")
				);
			}
			add_workflow_buttons(frm);
			add_queue_buttons(frm);
			frm.set_query("assigned_to", () => ({
				query: "ticket_system.service_operations.services.workflow.group_user_query",
				filters: { assignment_group: frm.doc.assignment_group },
			}));
		}
	},
	impact(frm) {
		frm.trigger("show_priority_hint");
	},
	urgency(frm) {
		frm.trigger("show_priority_hint");
	},
	show_priority_hint(frm) {
		if (frm.doc.impact && frm.doc.urgency && !frm.doc.override_reason) {
			frm.dashboard.set_headline(
				__("Priority is calculated server-side from Impact and Urgency on save.")
			);
		}
	},
	status(frm) {
		prompt_for_hold(frm);
	},
	customer_equipment(frm) {
		if (!frm.doc.customer_equipment) return;
		frappe.db.get_doc("Customer Equipment", frm.doc.customer_equipment).then((equipment) => {
			if (!frm.doc.customer) frm.set_value("customer", equipment.customer);
			frm.set_value("customer_site", equipment.customer_site);
			frm.set_value("item_code", equipment.item_code);
			frm.set_value("item_name", equipment.item_name);
			frm.set_value("serial_no", equipment.serial_no);
			frm.set_value("asset", equipment.asset);
			frm.set_value("service_contract", equipment.service_contract);
		});
	},
});

function show_system_times(frm) {
	// System Settings hides empty read-only fields. These stamps stay on the form while they are still empty.
	for (const fieldname of ["acknowledged_at", "first_response_datetime"]) {
		const field = frm.get_field(fieldname);
		if (!field) continue;
		field.df.get_status = () => "Read";
		field.refresh();
	}
}

function add_workflow_buttons(frm) {
	const closed = ["Closed", "Cancelled"].includes(frm.doc.status);
	if (
		!closed &&
		frm.doc.escalation_state !== "Pending Approval" &&
		frm.doc.assignment_group &&
		frm.doc.assigned_to === frappe.session.user
	) {
		frm.add_custom_button(__("Escalate"), () => {
			prompt_handover((work_done, findings) => {
				call_gate(frm, "request_escalation", { work_done, findings });
			});
		}, __("Workflow"));
	}
	if (frm.doc.escalation_state === "Pending Approval") {
		frm.add_custom_button(__("Approve Escalation"), () => call_gate(frm, "approve_escalation"), __("Workflow"));
		frm.add_custom_button(__("Reject Escalation"), () => call_gate(frm, "reject_escalation"), __("Workflow"));
	}
	if (!closed && frm.doc.status !== "Resolved" && frm.doc.cancellation_state !== "Pending Approval") {
		frm.add_custom_button(__("Request Cancellation"), () => {
			prompt_text(__("Why is this ticket being cancelled?"), __("Request cancellation"), (reason) => {
				call_gate(frm, "request_cancellation", { reason });
			});
		}, __("Workflow"));
	}
	if (frm.doc.cancellation_state === "Pending Approval") {
		frm.add_custom_button(__("Approve Cancellation"), () => call_gate(frm, "approve_cancellation"), __("Workflow"));
		frm.add_custom_button(__("Reject Cancellation"), () => call_gate(frm, "reject_cancellation"), __("Workflow"));
	}
	if (frm.doc.information_status === "Missing" && !["Closed", "Cancelled", "Resolved"].includes(frm.doc.status)) {
		frm.add_custom_button(__("Await Customer"), () => {
			prompt_text(__("Why is this ticket on hold?"), __("Hold"), (reason) => {
				call_gate(frm, "await_customer_details", { reason });
			});
		}, __("Workflow"));
		frm.add_custom_button(__("Escalate Missing Details"), () => {
			prompt_handover((work_done, findings) => {
				call_gate(frm, "escalate_missing_details", { work_done, findings });
			});
		}, __("Workflow"));
	}
	if (frm.doc.status === "Reopen Requested") {
		frm.add_custom_button(__("Mark Valid"), () => call_gate(frm, "mark_reopen_valid"), __("Workflow"));
		frm.add_custom_button(__("Not Valid"), () => call_gate(frm, "mark_reopen_invalid"), __("Workflow"));
	}
}

function add_queue_buttons(frm) {
	if (["Closed", "Cancelled"].includes(frm.doc.status) || !frm.doc.assignment_group) return;
	frappe.call({
		method: "ticket_system.service_operations.services.workflow.queue_button_state",
		args: { ticket: frm.doc.name },
		callback(r) {
			const state = r.message || {};
			if (state.can_accept) {
				frm.add_custom_button(__("Accept"), () => call_gate(frm, "accept_ticket"), __("Workflow"));
			}
			if (state.can_assign) {
				frm.add_custom_button(
					__("Assign to member"),
					() => {
						const dialog = new frappe.ui.Dialog({
							title: __("Assign to member"),
							fields: [
								{
									fieldname: "user",
									fieldtype: "Link",
									options: "User",
									label: __("Member"),
									reqd: 1,
									get_query: () => ({
										query: "ticket_system.service_operations.services.workflow.group_user_query",
										filters: { assignment_group: frm.doc.assignment_group },
									}),
								},
							],
						});
						dialog.set_primary_action(__("Assign"), () => {
							const values = dialog.get_values();
							if (!values) return;
							dialog.hide();
							call_gate(frm, "assign_to_member", { user: values.user });
						});
						dialog.show();
					},
					__("Workflow")
				);
			}
		},
	});
}

const HOLD_STATUSES = ["Pending", "Awaiting Customer", "Awaiting Parts"];

function prompt_for_hold(frm) {
	if (frm._suppress_hold_prompt) {
		frm._previous_status = frm.doc.status;
		return;
	}
	const previous = frm._previous_status;
	const next = frm.doc.status;
	if (!previous || previous === next || !HOLD_STATUSES.includes(next)) {
		frm._previous_status = next;
		return;
	}
	prompt_text(
		__("Why is this ticket on hold?"),
		__("Hold"),
		(reason) => {
			frm._suppress_hold_prompt = true;
			frm.set_value("hold_reason", reason).then(() => {
				frm._previous_status = next;
				frm._suppress_hold_prompt = false;
			});
		},
		() => {
			frm._suppress_hold_prompt = true;
			frm.set_value("status", previous).then(() => {
				frm._previous_status = previous;
				frm._suppress_hold_prompt = false;
			});
		}
	);
}

function prompt_handover(done) {
	const dialog = new frappe.ui.Dialog({
		title: __("Escalate"),
		fields: [
			{
				fieldname: "work_done",
				fieldtype: "Small Text",
				label: __("Work done on this ticket"),
				reqd: 1,
			},
			{
				fieldname: "findings",
				fieldtype: "Small Text",
				label: __("Findings for the next help desk"),
				reqd: 1,
			},
		],
	});
	dialog.set_primary_action(__("Escalate"), () => {
		const values = dialog.get_values();
		if (!values) return;
		dialog.hide();
		done(values.work_done, values.findings);
	});
	dialog.show();
}

function prompt_text(label, title, done, on_cancel) {
	const dialog = new frappe.ui.Dialog({
		title,
		fields: [{ fieldname: "reason", fieldtype: "Small Text", label, reqd: 1 }],
	});
	let submitted = false;
	dialog.set_primary_action(__("Submit"), () => {
		const values = dialog.get_values();
		if (!values) return;
		submitted = true;
		dialog.hide();
		done(values.reason);
	});
	dialog.onhide = () => {
		if (!submitted && on_cancel) on_cancel();
	};
	dialog.show();
}

function call_gate(frm, method, args) {
	frm.call({ method, doc: frm.doc, args: args || {}, freeze: true }).then(() => frm.reload_doc());
}

const PHOTO_LIMIT = 10 * 1024 * 1024;
const VIDEO_LIMIT = 25 * 1024 * 1024;
const MAX_MEDIA = 4;

function setup_comment_media(frm) {
	const box = frm.comment_box;
	if (!box || frm.is_new() || !box.comment_wrapper || box._ticket_media) return;
	box._ticket_media = [];

	const header = box.comment_wrapper.find(".comment-input-header");
	header.css({ display: "flex", "align-items": "center", "justify-content": "space-between", gap: "8px" });
	const add = $(`
		<button type="button" class="btn btn-xs btn-default">
			${__("Add media")}
		</button>
	`);
	const input = $(`
		<input type="file" class="hidden" multiple
			accept="image/png,image/jpeg,image/gif,image/webp,image/bmp,image/heic,image/heif,video/mp4,video/webm,video/quicktime,video/ogg">
	`);
	header.append(add).append(input);

	const preview = $(`<div class="ticket-comment-media" style="display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 0 48px;"></div>`);
	box.comment_wrapper.find(".comment-input-container").after(preview);

	add.on("click", () => input.trigger("click"));
	input.on("change", () => {
		take_media(box, input[0].files, preview);
		input.val("");
	});

	const update = box.update_state.bind(box);
	box.update_state = () => {
		update();
		if (box._ticket_media.length) box.button.removeClass("hidden").addClass("btn-primary");
	};

	const original = box.on_submit;
	box.on_submit = (comment) => submit_comment(frm, box, preview, comment, original);
}

function take_media(box, list, preview) {
	const problems = [];
	Array.from(list || []).forEach((file) => {
		if (box._ticket_media.length >= MAX_MEDIA) {
			problems.push(__("You can add up to {0} files.", [MAX_MEDIA]));
			return;
		}
		const kind = media_kind(file);
		if (!kind) {
			problems.push(__("{0} is not a photo or a video.", [file.name || __("That file")]));
			return;
		}
		if (!file.size) {
			problems.push(__("That file did not come through. Choose it again."));
			return;
		}
		const limit = kind === "video" ? VIDEO_LIMIT : PHOTO_LIMIT;
		if (file.size > limit) {
			problems.push(
				kind === "video"
					? __("{0} must be under 25 MB.", [file.name])
					: __("{0} must be under 10 MB.", [file.name])
			);
			return;
		}
		box._ticket_media.push({
			id: frappe.utils.get_random(8),
			file,
			kind,
			url: URL.createObjectURL(file),
		});
	});
	render_media(box, preview);
	box.update_state();
	if (problems.length) frappe.msgprint({ message: problems[0], indicator: "orange" });
}

function render_media(box, preview) {
	preview.empty();
	box._ticket_media.forEach((item) => {
		const node = $(`<div style="position:relative;"></div>`);
		if (item.kind === "video") {
			node.append(
				`<video src="${item.url}" muted style="width:72px;height:72px;object-fit:cover;border-radius:8px;background:#111;"></video>`
			);
		} else {
			node.append(
				`<img src="${item.url}" alt="" style="width:72px;height:72px;object-fit:cover;border-radius:8px;">`
			);
		}
		const remove = $(
			`<button type="button" class="btn btn-xs btn-secondary" style="position:absolute;top:-6px;right:-6px;line-height:1;">×</button>`
		);
		remove.on("click", () => {
			URL.revokeObjectURL(item.url);
			box._ticket_media = box._ticket_media.filter((entry) => entry.id !== item.id);
			render_media(box, preview);
			box.update_state();
		});
		node.append(remove);
		preview.append(node);
	});
}

function submit_comment(frm, box, preview, comment, original) {
	const files = box._ticket_media.slice();
	const text = strip_html(comment || "").trim();
	if (!text && !files.length && !(comment || "").includes("img")) return;
	if (!files.length) return original(comment);

	box.disable();
	upload_media(frm, files)
		.then((html) =>
			frappe.xcall("frappe.desk.form.utils.add_comment", {
				reference_doctype: frm.doctype,
				reference_name: frm.docname,
				content: `${comment || ""}${html}`,
				comment_email: frappe.session.user,
				comment_by: frappe.session.user_fullname,
			})
		)
		.then(() => {
			files.forEach((item) => URL.revokeObjectURL(item.url));
			box._ticket_media = [];
			render_media(box, preview);
			box.set_value("");
			frappe.utils.play_sound("click");
		})
		.catch((error) => {
			frappe.msgprint({ message: error?.message || __("Could not add the media."), indicator: "red" });
		})
		.finally(() => box.enable());
}

function upload_media(frm, files) {
	return files.reduce(
		(chain, item) => chain.then((html) => upload_one(frm, item.file).then((doc) => html + media_markup(doc, item))),
		Promise.resolve("")
	);
}

function upload_one(frm, file) {
	return new Promise((resolve, reject) => {
		const data = new FormData();
		data.append("file", file, file.name);
		data.append("is_private", "1");
		data.append("folder", "Home/Attachments");
		data.append("doctype", frm.doctype);
		data.append("docname", frm.docname);
		const xhr = new XMLHttpRequest();
		xhr.open("POST", "/api/method/upload_file", true);
		xhr.setRequestHeader("Accept", "application/json");
		xhr.setRequestHeader("X-Frappe-CSRF-Token", frappe.csrf_token);
		xhr.onload = () => {
			let body = {};
			try {
				body = JSON.parse(xhr.responseText || "{}");
			} catch (error) {
				reject(new Error(__("Could not add the media.")));
				return;
			}
			if (xhr.status >= 400 || body.exc || body.exception) {
				reject(new Error(server_error(body) || __("Could not add the media.")));
				return;
			}
			resolve(body.message || {});
		};
		xhr.onerror = () => reject(new Error(__("Could not add the media.")));
		xhr.send(data);
	});
}

function media_markup(doc, item) {
	const url = frappe.utils.escape_html(doc.file_url || "");
	const name = frappe.utils.escape_html(doc.file_name || item.file.name || "Media");
	if (!url.startsWith("/")) throw new Error(__("Could not add the media."));
	if (item.kind === "video") return `<p><video src="${url}" controls></video></p>`;
	return `<p><img src="${url}" alt="${name}"></p>`;
}

function media_kind(file) {
	const type = String(file.type || "").toLowerCase();
	const name = String(file.name || "").toLowerCase();
	if (type === "image/svg+xml" || name.endsWith(".svg")) return "";
	if (type.startsWith("image/") || /\.(png|jpe?g|gif|webp|bmp|heic|heif)$/.test(name)) return "image";
	if (type.startsWith("video/") || /\.(mp4|webm|mov|m4v|ogg|3gp)$/.test(name)) return "video";
	return "";
}

function server_error(body) {
	try {
		return JSON.parse(body._server_messages || "[]")
			.map((item) => {
				const parsed = typeof item === "string" ? JSON.parse(item) : item;
				return strip_html(parsed.message || "");
			})
			.filter(Boolean)
			.join(" ");
	} catch (error) {
		return "";
	}
}
