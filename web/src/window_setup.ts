import $ from "jquery";
import _ from "lodash";

import * as resize_handler from "./resize.ts";
import {page_params} from "./page_params.ts";
import {user_settings} from "./user_settings.ts";

/**
 * This module handles window-level setup and body class management.
 * Extracted from ui_init.js to improve code organization.
 */

export function initialize_window_handlers(): void {
    $(window).on("resize", _.throttle(resize_handler.handler, 50));

    $(window).on("blur", () => {
        $(document.body).addClass("window_blurred");
    });

    $(window).on("focus", () => {
        $(document.body).removeClass("window_blurred");
    });

    // A little hackish, because it doesn't seem to totally get us the
    // exact right width for the compose box, but, close enough for now.
    resize_handler.handler();
}

export function initialize_body_classes(): void {
    if (page_params.is_spectator) {
        $("body").addClass("spectator-view");
    }

    if (user_settings.high_contrast_mode) {
        $("body").addClass("high-contrast");
    }
}