import { patch } from "@web/core/utils/patch";
import { useState } from "@odoo/owl";
import { qrCodeSrc } from "@point_of_sale/utils";
import { ActionpadWidget } from "@point_of_sale/app/screens/product_screen/action_pad/action_pad";
import { OrderReceipt } from "@point_of_sale/app/screens/receipt_screen/receipt/order_receipt";
import { PosStore } from "@point_of_sale/app/store/pos_store";
import { PosOrder } from "@point_of_sale/app/models/pos_order";
import { _t } from "@web/core/l10n/translation";
import { AlertDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

patch(PosOrder.prototype, {
    export_for_printing() {
        const data = super.export_for_printing(...arguments);
        const verificationCode = this.chebuVerificationCode || false;
        const receiptNumber = verificationCode || this.pos_reference || this.uuid;
        const receiptQr = receiptNumber ? qrCodeSrc(receiptNumber, { size: 180 }) : false;
        return {
            ...data,
            chebuVerificationCode: verificationCode,
            chebuVerificationQr: verificationCode ? receiptQr : false,
            chebuReceiptNumber: receiptNumber || false,
            chebuReceiptQr: receiptQr,
            chebuReceiptLabel: verificationCode
                ? _t("CASHIER QR CODE")
                : _t("RECEIPT QR CODE"),
            chebuReceiptHint: verificationCode
                ? _t("Scan here")
                : _t("Scan to identify this receipt."),
        };
    },
});

patch(PosStore.prototype, {
    async setup(...args) {
        const result = await super.setup(...args);
        this.chebuNewOrderHandler = (payload) => {
            const cashierRegister = this.chebu_register;
            if (cashierRegister && cashierRegister.register_type !== "cashier") {
                return;
            }
            if (
                cashierRegister &&
                payload.cashier_register_id &&
                cashierRegister.id !== payload.cashier_register_id
            ) {
                return;
            }
            const message =
                payload.message ||
                _t("A new sales order is waiting for payment. Open Orders to review it.");
            this.notification.add(message, {
                title: _t("New Order Ready for Payment"),
                type: "info",
                sticky: true,
                buttons: [
                    {
                        name: _t("Open Orders"),
                        primary: true,
                        onClick: () => this.showScreen("ChebuOrdersScreen"),
                    },
                ],
            });
        };
        this.bus.subscribe("chebu_pos.new_order", this.chebuNewOrderHandler);
        await this.bus.start();
        return result;
    },
});

patch(ActionpadWidget.prototype, {
    setup() {
        super.setup(...arguments);
        this.chebuSending = useState({ active: false });
    },

    async chebuPrintReceipt(order) {
        const printed = await this.pos.printer.print(
            OrderReceipt,
            {
                data: this.pos.orderExportForPrinting(order),
                formatCurrency: this.pos.env.utils.formatCurrency,
                basic_receipt: false,
            },
            { webPrintFallback: true }
        );
        order.nb_print = (order.nb_print || 0) + 1;
        if (typeof order.id === "number" && printed) {
            await this.pos.data.write("pos.order", [order.id], { nb_print: order.nb_print });
        }
    },

    async chebuSendToCashier() {
        const order = this.pos.get_order();
        if (!order || order.is_empty()) {
            this.pos.dialog.add(AlertDialog, {
                title: _t("Empty Order"),
                body: _t("Add at least one product to proceed."),
            });
            return;
        }
        if (this.chebuSending.active) {
            return;
        }
        if (order.payment_ids.length) {
            this.pos.dialog.add(AlertDialog, {
                title: _t("Payment Already Started"),
                body: _t("Remove the payment lines before sending this order to the cashier."),
            });
            return;
        }

        this.chebuSending.active = true;
        this.pos.env.services.ui.block();
        try {
            const response = await this.pos.data.call(
                "pos.order",
                "chebu_submit_to_cashier",
                [order.serialize({ orm: true })]
            );
            order.chebuVerificationCode = response.verification_code;
            await this.pos.data.call(
                "pos.order",
                "chebu_confirm_cashier_handoff",
                [response.id, order.uuid]
            );
            try {
                await this.chebuPrintReceipt(order);
            } catch {
                this.pos.notification.add(
                    _t(
                        "Order %s reached the cashier, but its receipt could not be printed. Retry to print it.",
                        response.verification_code
                    ),
                    { type: "warning", sticky: true }
                );
                return;
            }
            this.pos.removePendingOrder(order);
            this.pos.data.localDeleteCascade(order);
            this.pos.selectEmptyOrder();
            this.pos.notification.add(
                _t(
                    "Print dialog opened for receipt %s; order sent to the cashier.",
                    response.verification_code
                ),
                { type: "success" }
            );
        } catch (error) {
            this.pos.dialog.add(AlertDialog, {
                title: _t("Could Not Send Order"),
                body: error.message || _t("The order could not be sent to the cashier."),
            });
        } finally {
            this.chebuSending.active = false;
            this.pos.env.services.ui.unblock();
        }
    },
});
