import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { usePos } from "@point_of_sale/app/store/pos_hook";

export class ChebuOrdersScreen extends Component {
    static template = "chebu_pos.ChebuOrdersScreen";
    static props = {};
    static storeOnOrder = false;

    setup() {
        this.pos = usePos();
        this.state = useState({
            orders: [],
            filter: "all",
            loading: true,
            error: "",
            actionError: "",
            actionMessage: "",
            selectedOrderId: false,
            paymentMethodId: "",
            processingOrderId: false,
        });
        onWillStart(() => this.loadOrders());
        this.onNewOrder = () => {
            if (this.isCashierRegister) {
                this.loadOrders();
            }
        };
        this.pos.bus.subscribe("chebu_pos.new_order", this.onNewOrder);
        onWillUnmount(() => {
            this.pos.bus.unsubscribe("chebu_pos.new_order", this.onNewOrder);
        });
    }

    async loadOrders() {
        const register = this.pos.chebu_register;
        if (!register?.id) {
            this.state.error = _t("Open a Sales or Cashier register to view orders.");
            this.state.loading = false;
            return;
        }
        this.state.loading = true;
        this.state.error = "";
        try {
            this.state.orders = await this.pos.data.call(
                "pos.order",
                "chebu_get_register_orders",
                [register.id, 500]
            );
        } catch (error) {
            this.state.error =
                error?.data?.message || error?.message || _t("Orders could not be loaded.");
        } finally {
            this.state.loading = false;
        }
    }

    get visibleOrders() {
        if (this.state.filter === "all") {
            return this.state.orders;
        }
        return this.state.orders.filter((order) =>
            this.state.filter === "paid"
                ? order.payment_state === "paid"
                : order.payment_state === "awaiting"
        );
    }

    get isCashierRegister() {
        return this.pos.chebu_register?.register_type === "cashier";
    }

    get paidCount() {
        return this.state.orders.filter((order) => order.payment_state === "paid").length;
    }

    get unpaidCount() {
        return this.state.orders.filter((order) => order.payment_state === "awaiting").length;
    }

    get visibleTotal() {
        return this.visibleOrders.reduce((total, order) => total + (order.amount_total || 0), 0);
    }

    setFilter(filter) {
        this.state.filter = filter;
    }

    openOrder(order) {
        this.state.actionError = "";
        this.state.actionMessage = "";
        if (this.state.selectedOrderId === order.id) {
            this.state.selectedOrderId = false;
            this.state.paymentMethodId = "";
            return;
        }
        this.state.selectedOrderId = order.id;
        this.state.paymentMethodId = order.payment_methods?.[0]?.id?.toString() || "";
    }

    async processPayment(order) {
        const register = this.pos.chebu_register;
        const paymentMethodId = Number(this.state.paymentMethodId);
        if (!register?.id || !paymentMethodId || this.state.processingOrderId) {
            return;
        }
        this.state.processingOrderId = order.id;
        this.state.actionError = "";
        this.state.actionMessage = "";
        try {
            await this.pos.data.call(
                "pos.order",
                "chebu_process_cashier_order",
                [register.id, order.id, paymentMethodId]
            );
            this.state.actionMessage = _t("Payment confirmed. The order is now paid.");
            this.pos.notification.add(this.state.actionMessage, { type: "success" });
            await this.loadOrders();
        } catch (error) {
            this.state.actionError =
                error?.data?.message || error?.message || _t("Payment could not be confirmed.");
        } finally {
            this.state.processingOrderId = false;
        }
    }

    formatAmount(amount, currencySymbol) {
        const formatted = new Intl.NumberFormat(undefined, {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        }).format(amount || 0);
        return `${currencySymbol || ""} ${formatted}`.trim();
    }

    formatDate(value) {
        if (!value) {
            return "";
        }
        const date = new Date(`${value.replace(" ", "T")}Z`);
        return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
    }

    backToRegister() {
        this.pos.showScreen("ProductScreen");
    }
}

registry.category("pos_screens").add("ChebuOrdersScreen", ChebuOrdersScreen);
