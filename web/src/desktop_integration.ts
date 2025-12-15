import $ from "jquery";
import assert from "minimalistic-assert";
import * as z from "zod/mini";

import * as browser_history from "./browser_history.ts";
import * as channel from "./channel.ts";
import {electron_bridge} from "./electron_bridge.ts";
import * as feedback_widget from "./feedback_widget.ts";
import {$t} from "./i18n.ts";
import * as message_store from "./message_store.ts";
import * as message_view from "./message_view.ts";
import * as stream_data from "./stream_data.ts";

export function initialize(): void {
    if (electron_bridge === undefined) {
        return;
    }

    electron_bridge.on_event("logout", () => {
        $("#logout_form").trigger("submit");
    });

    electron_bridge.on_event("show-keyboard-shortcuts", () => {
        browser_history.go_to_location("keyboard-shortcuts");
    });

    electron_bridge.on_event("show-notification-settings", () => {
        browser_history.go_to_location("settings/notifications");
    });

    // The code below is for sending a message received from notification reply which
    // is often referred to as inline reply feature. This is done so desktop app doesn't
    // have to depend on channel.post for setting crsf_token and message_view.narrow_by_topic
    // to narrow to the message being sent.
    electron_bridge.set_send_notification_reply_message_supported?.(true);
    electron_bridge.on_event("send_notification_reply_message", (message_id, reply) => {
        const message = message_store.get(message_id);
        assert(message !== undefined);
        const data = {
            type: message.type,
            content: reply,
            ...(message.type === "private"
                ? {
                      to: message.reply_to,
                  }
                : {
                      to: stream_data.get_stream_name_from_id(message.stream_id),
                      topic: message.topic,
                  }),
        };

        const success = (): void => {
            if (message.type === "stream") {
                message_view.narrow_by_topic(message_id, {trigger: "desktop_notification_reply"});
            } else {
                message_view.narrow_by_recipient(message_id, {
                    trigger: "desktop_notification_reply",
                });
            }
        };

        const error = (error: JQuery.jqXHR): void => {
            assert(electron_bridge !== undefined);
            electron_bridge.send_event("send_notification_reply_message_failed", {
                data,
                message_id,
                error,
            });
        };

        channel.post({
            url: "/json/messages",
            data,
            success,
            error,
        });
    });

    $(document).on("click", "#open-self-hosted-billing", (event) => {
        event.preventDefault();

        const url = "/json/self-hosted-billing";

        channel.get({
            url,
            success(raw_data) {
                const data = z
                    .object({result: z.literal("success"), billing_access_url: z.string()})
                    .parse(raw_data);
                window.open(data.billing_access_url, "_blank", "noopener,noreferrer");
            },
            error(xhr) {
                const parsed = z
                    .object({result: z.literal("error"), msg: z.string()})
                    .safeParse(xhr.responseJSON);
                if (parsed.success) {
                    feedback_widget.show({
                        populate($container) {
                            $container.text(parsed.data.msg);
                        },
                        title_text: $t({defaultMessage: "Error"}),
                    });
                }
            },
        });
    });
}

export async function openBillingWithDesktopAuth(billingUrl: string): Promise<void> {
    /**
     * Open billing page with desktop session authentication.
     *
     * This function generates a desktop session token and appends it to the billing URL
     * to provide secure access without requiring additional login.
     *
     * @param billingUrl - The base billing URL to open
     */
    if (electron_bridge === undefined) {
        // If not in desktop app, open normally
        window.open(billingUrl, "_blank", "noopener,noreferrer");
        return;
    }

    try {
        // Generate desktop session token
        const tokenResponse = await channel.post({
            url: "/json/desktop-session/generate",
            data: {},
        });

        const tokenData = z
            .object({
                result: z.literal("success"),
                desktop_session_token: z.string(),
            })
            .parse(tokenResponse);

        // Append token to billing URL
        const separator = billingUrl.includes("?") ? "&" : "?";
        const authenticatedUrl = `${billingUrl}${separator}desktop_session_token=${tokenData.desktop_session_token}`;

        // Open URL with desktop authentication
        window.open(authenticatedUrl, "_blank", "noopener,noreferrer");

    } catch (error) {
        console.error("Failed to generate desktop session token:", error);

        // Fallback to opening without token
        feedback_widget.show({
            populate($container) {
                $container.text(
                    $t({
                        defaultMessage: "Unable to authenticate for billing access. Opening regular billing page.",
                    })
                );
            },
            title_text: $t({defaultMessage: "Authentication Error"}),
        });

        window.open(billingUrl, "_blank", "noopener,noreferrer");
    }
}

export function setupDesktopBillingHandlers(): void {
    /**
     * Set up click handlers for billing links that should use desktop authentication.
     *
     * This function should be called during page initialization to enhance billing links
     * with desktop session authentication when running in the desktop app.
     */
    if (electron_bridge === undefined) {
        return;
    }

    // Enhance billing links with desktop authentication
    $(document).on("click", "a[href*='/billing/'], a[href*='/plans/'], a[href*='/upgrade/']", async (event) => {
        const $link = $(event.currentTarget);
        const href = $link.attr("href");

        if (!href || $link.data("desktop-enhanced")) {
            return; // Skip if no href or already enhanced
        }

        // Mark as enhanced to avoid double-processing
        $link.data("desktop-enhanced", "true");

        // Only handle external billing URLs, not same-page navigation
        if (href.startsWith("http") || href.startsWith("/")) {
            event.preventDefault();

            // Convert relative URLs to absolute
            const fullUrl = href.startsWith("http") ? href : window.location.origin + href;

            await openBillingWithDesktopAuth(fullUrl);
        }
    });

    // Handle special desktop billing buttons
    $(document).on("click", "[data-desktop-billing]", async (event) => {
        event.preventDefault();

        const billingUrl = $(event.currentTarget).data("desktop-billing") as string;
        if (billingUrl) {
            await openBillingWithDesktopAuth(billingUrl);
        }
    });
}
