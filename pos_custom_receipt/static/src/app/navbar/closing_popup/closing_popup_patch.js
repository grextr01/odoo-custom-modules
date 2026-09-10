import { ClosePosPopup } from "@point_of_sale/app/navbar/closing_popup/closing_popup";
import { patch } from "@web/core/utils/patch";
import { parseFloat } from "@web/views/fields/parsers";
import { ConnectionLostError } from "@web/core/network/rpc";

if (Array.isArray(ClosePosPopup.props)) {
    ClosePosPopup.props.push("counter_currency", "expected_cash_base", "expected_cash_counter", "exchange_rate", "outbound_cash_base", "outbound_cash_counter");
} else {
    Object.assign(ClosePosPopup.props, {
        counter_currency: { type: Object, optional: true },
        expected_cash_base: { type: Number, optional: true },
        expected_cash_counter: { type: Number, optional: true },
        exchange_rate: { type: Number, optional: true },
        outbound_cash_base: { type: Number, optional: true },
        outbound_cash_counter: { type: Number, optional: true },
    });
}

patch(ClosePosPopup.prototype, {
    getInitialState() {
        const initialState = super.getInitialState();
        if (this.pos.showLbpDualCurrency) {
            initialState.payments[this.props.default_cash_details.id] = {
                counted_base: "0",
                counted_counter: "0",
                counted: "0",
            };
        }
        return initialState;
    },

    getDifferenceBase() {
        const paymentId = this.props.default_cash_details.id;
        const counted = this.state.payments[paymentId].counted_base || "0";
        if (!this.env.utils.isValidFloat(counted)) {
            return NaN;
        }
        return parseFloat(counted) - this.props.expected_cash_base;
    },

    getDifferenceCounter() {
        const paymentId = this.props.default_cash_details.id;
        const counted = this.state.payments[paymentId].counted_counter || "0";
        if (!this.env.utils.isValidFloat(counted)) {
            return NaN;
        }
        return parseFloat(counted) - this.props.expected_cash_counter;
    },

    handleCashCountChange() {
        const paymentId = this.props.default_cash_details.id;
        const baseVal = this.env.utils.isValidFloat(this.state.payments[paymentId].counted_base)
            ? parseFloat(this.state.payments[paymentId].counted_base)
            : 0;
        const counterVal = this.env.utils.isValidFloat(this.state.payments[paymentId].counted_counter)
            ? parseFloat(this.state.payments[paymentId].counted_counter)
            : 0;
        
        const total = baseVal + this.pos.toBaseAmount(counterVal);
        this.state.payments[paymentId].counted = this.env.utils.formatCurrency(total, false);
    },

    async closeSession() {
        if (!this.pos.showLbpDualCurrency) {
            return super.closeSession();
        }
        
        this.pos._resetConnectedCashier();
        const syncSuccess = await this.pos.push_orders_with_closing_popup();
        if (!syncSuccess) {
            return;
        }

        const paymentId = this.props.default_cash_details.id;
        const baseVal = this.env.utils.isValidFloat(this.state.payments[paymentId].counted_base)
            ? parseFloat(this.state.payments[paymentId].counted_base)
            : 0;
        const counterVal = this.env.utils.isValidFloat(this.state.payments[paymentId].counted_counter)
            ? parseFloat(this.state.payments[paymentId].counted_counter)
            : 0;
        const total = parseFloat(this.state.payments[paymentId].counted);

        const response = await this.pos.data.call(
            "pos.session",
            "post_closing_cash_details_split",
            [this.pos.session.id, total, baseVal, counterVal]
        );

        if (!response.successful) {
            return this.handleClosingError(response);
        }

        try {
            await this.pos.data.call("pos.session", "update_closing_control_state_session", [
                this.pos.session.id,
                this.state.notes,
            ]);
        } catch (error) {
            if (!error.data && error.data.message !== "This session is already closed.") {
                throw error;
            }
        }

        try {
            const bankPaymentMethodDiffPairs = this.props.non_cash_payment_methods
                .filter((pm) => pm.type == "bank")
                .map((pm) => [pm.id, this.getDifference(pm.id)]);
            const response = await this.pos.data.call(
                "pos.session",
                "close_session_from_ui",
                [this.pos.session.id, bankPaymentMethodDiffPairs],
                {
                    context: {
                        login_number: odoo.login_number,
                    },
                }
            );
            if (!response.successful) {
                return this.handleClosingError(response);
            }
            localStorage.removeItem(`pos.session.${odoo.pos_config_id}`);
            location.reload();
        } catch (error) {
            if (error instanceof ConnectionLostError) {
                throw error;
            } else {
                await this.handleClosingControlError();
            }
        }
    }
});
