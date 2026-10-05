import { ClosePosPopup } from "@point_of_sale/app/navbar/closing_popup/closing_popup";
import { patch } from "@web/core/utils/patch";
import { parseFloat } from "@web/views/fields/parsers";
import { ConnectionLostError } from "@web/core/network/rpc";

if (Array.isArray(ClosePosPopup.props)) {
    ClosePosPopup.props.push(
        "all_payment_methods",
        "counter_currency",
        "expected_cash_base",
        "expected_cash_counter",
        "exchange_rate",
        "outbound_cash_base",
        "outbound_cash_counter",
        "cash_payments_base",
        "cash_payments_counter"
    );
} else {
    Object.assign(ClosePosPopup.props, {
        all_payment_methods: { type: Array, optional: true },
        counter_currency: { type: Object, optional: true },
        expected_cash_base: { type: Number, optional: true },
        expected_cash_counter: { type: Number, optional: true },
        exchange_rate: { type: Number, optional: true },
        outbound_cash_base: { type: Number, optional: true },
        outbound_cash_counter: { type: Number, optional: true },
        cash_payments_base: { type: Number, optional: true },
        cash_payments_counter: { type: Number, optional: true },
    });
}

patch(ClosePosPopup.prototype, {
    get allPaymentMethods() {
        if (this.props.all_payment_methods && this.props.all_payment_methods.length > 0) {
            return this.props.all_payment_methods;
        }
        const list = [];
        if (this.props.default_cash_details?.id) {
            list.push({
                ...this.props.default_cash_details,
                is_cash: true,
                is_counter_currency: false,
                currency_id: this.pos.currency.id,
                payment_currency_id: this.pos.currency.id,
                currency_symbol: this.pos.currency.symbol || "ل.ل",
                expected_amount: this.props.expected_cash_base !== undefined ? this.props.expected_cash_base : this.props.default_cash_details.amount,
                payment_amount: this.props.cash_payments_base !== undefined ? this.props.cash_payments_base : this.props.default_cash_details.payment_amount,
                outbound_amount: this.props.outbound_cash_base || 0,
            });
        }
        if (this.props.non_cash_payment_methods) {
            this.props.non_cash_payment_methods.forEach((pm) => {
                const isCash = pm.type === "cash";
                const isCounter = this.isCounterPm(pm);
                const currId = pm.currency_id || (isCounter ? (this.props.counter_currency?.id || 1) : this.pos.currency.id);
                list.push({
                    ...pm,
                    is_cash: isCash,
                    is_counter_currency: isCounter,
                    currency_id: currId,
                    payment_currency_id: pm.payment_currency_id || currId,
                    currency_symbol: this.getPmSymbol(pm),
                    opening: isCash ? (isCounter ? (this.pos.session.opening_cash_counter || 0) : (this.pos.session.opening_cash_base || 0)) : 0,
                    expected_amount: isCash ? (isCounter ? (this.props.expected_cash_counter || pm.amount) : (this.props.expected_cash_base || pm.amount)) : pm.amount,
                    payment_amount: isCash ? (isCounter ? this.props.cash_payments_counter : this.props.cash_payments_base) : pm.amount,
                    outbound_amount: isCash ? (isCounter ? this.props.outbound_cash_counter : this.props.outbound_cash_base) : 0,
                });
            });
        }
        return list;
    },

    getLbpCashMethod() {
        return (
            this.allPaymentMethods.find((pm) => pm.is_cash && !this.isCounterPm(pm)) ||
            this.allPaymentMethods.find((pm) => pm.is_cash && pm.name?.includes("LBP")) ||
            this.allPaymentMethods.find((pm) => pm.is_cash) ||
            this.props.default_cash_details
        );
    },

    getUsdCashMethod() {
        return (
            this.allPaymentMethods.find((pm) => pm.is_cash && this.isCounterPm(pm)) ||
            this.allPaymentMethods.find((pm) => pm.is_cash && (pm.name?.includes("USD") || pm.name?.includes("$")))
        );
    },

    getInitialState() {
        const initialState = super.getInitialState();
        if (this.pos.showLbpDualCurrency) {
            initialState.counted_lbp = "0";
            initialState.counted_usd = "0";
            if (this.props.default_cash_details?.id) {
                initialState.payments[this.props.default_cash_details.id] = {
                    counted_base: "0",
                    counted_counter: "0",
                    counted: "0",
                };
            }
            this.allPaymentMethods.forEach((pm) => {
                if (!initialState.payments[pm.id]) {
                    initialState.payments[pm.id] = {};
                }
                if (pm.is_cash) {
                    initialState.payments[pm.id].counted = "0";
                } else if (pm.type === "bank") {
                    const decimals = this.isCounterPm(pm) ? 2 : (this.pos.currency.decimal_places || 0);
                    initialState.payments[pm.id].counted = (pm.payment_amount || pm.amount || 0).toFixed(decimals);
                }
            });
        }
        return initialState;
    },

    isCounterPm(pm) {
        if (!pm) return false;
        if (pm.is_counter_currency) return true;
        const name = (pm.name || "").toUpperCase();
        if (name.includes("USD") || name.includes("$")) return true;
        if (pm.currency_symbol === "$" || pm.currency_name === "USD" || pm.symbol === "$") return true;
        const counterId = this.props.counter_currency?.id || this.pos.getCounterCurrency()?.id;
        const pmCurrId = pm.currency_id?.id || pm.currency_id || pm.payment_currency_id?.id || pm.payment_currency_id;
        if (counterId && pmCurrId && Number(counterId) === Number(pmCurrId)) return true;
        const journalCurrId = pm.journal_id?.currency_id?.id || pm.journal_id?.currency_id;
        if (counterId && journalCurrId && Number(counterId) === Number(journalCurrId)) return true;
        const pmRecord = this.pos.models?.["pos.payment.method"]?.get(pm.id);
        if (pmRecord && this.pos.isCounterCurrencyPaymentMethod(pmRecord)) return true;
        return false;
    },

    getPmSymbol(pm) {
        if (this.isCounterPm(pm)) {
            return pm?.currency_symbol || this.props.counter_currency?.symbol || "$";
        }
        return pm?.currency_symbol || this.pos.currency?.symbol || "ل.ل";
    },

    setup() {
        super.setup();
        if (this.env?.utils) {
            const originalFormat = this.env.utils.formatCurrency;
            this.env.utils.formatCurrency = (value, currencyOrHasSymbol = true, hasSymbol = true) => {
                if (currencyOrHasSymbol && typeof currencyOrHasSymbol === "object") {
                    return this.formatMethodCurrency(value, currencyOrHasSymbol);
                }
                return originalFormat(value, currencyOrHasSymbol);
            };
        }
    },

    formatMethodCurrency(amount, paymentMethod) {
        if (!paymentMethod) {
            return this.env.utils.formatCurrency(amount);
        }
        let pm = paymentMethod;
        if (typeof paymentMethod === "number") {
            pm = this.allPaymentMethods.find((p) => p.id === paymentMethod) || 
                 this.pos.models?.["pos.payment.method"]?.get(paymentMethod) || 
                 { id: paymentMethod };
        }
        const isCounter = this.isCounterPm(pm);
        const num = Number(amount) || 0;
        if (isCounter) {
            const symbol = pm.currency_symbol || pm.payment_currency_id?.symbol || this.props.counter_currency?.symbol || "$";
            const decimals = 2;
            const formatted = Math.abs(num).toLocaleString("en-US", {
                minimumFractionDigits: decimals,
                maximumFractionDigits: decimals,
            });
            return num < 0 ? `-${symbol} ${formatted}` : `${symbol} ${formatted}`;
        } else {
            const symbol = pm.currency_symbol || this.pos.currency?.symbol || "ل.ل";
            const decimals = 0;
            const formatted = Math.abs(Math.round(num)).toLocaleString("en-US");
            return num < 0 ? `-${formatted} ${symbol}` : `${formatted} ${symbol}`;
        }
    },

    formatPmAmount(pm, amount) {
        return this.formatMethodCurrency(amount, pm);
    },

    formatUsdAmount(amount) {
        const symbol = this.props.counter_currency?.symbol || "$";
        const num = Number(amount) || 0;
        const formatted = Math.abs(num).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        return num < 0 ? `-${symbol} ${formatted}` : `${symbol} ${formatted}`;
    },

    formatLbpAmount(amount) {
        const symbol = this.pos.currency?.symbol || "ل.ل";
        const num = Number(amount) || 0;
        const formatted = Math.abs(Math.round(num)).toLocaleString("en-US");
        return num < 0 ? `-${formatted} ${symbol}` : `${formatted} ${symbol}`;
    },

    getPmCounted(pm) {
        if (!pm) return 0;
        if (pm.is_cash) {
            if (this.isCounterPm(pm)) {
                return this.env.utils.isValidFloat(this.state.counted_usd) ? parseFloat(this.state.counted_usd) : 0;
            } else {
                return this.env.utils.isValidFloat(this.state.counted_lbp) ? parseFloat(this.state.counted_lbp) : 0;
            }
        }
        const countedStr = this.state.payments[pm.id]?.counted;
        return this.env.utils.isValidFloat(countedStr) ? parseFloat(countedStr) : 0;
    },

    getPmDifference(pm) {
        if (!pm) return 0;
        const counted = this.getPmCounted(pm);
        const expected = pm.expected_amount !== undefined ? pm.expected_amount : (pm.amount || 0);
        const diff = counted - expected;
        if (this.isCounterPm(pm)) {
            return Math.abs(diff) < 0.0001 ? 0 : diff;
        }
        return Math.abs(diff) < 0.01 ? 0 : diff;
    },

    getDifferenceBase() {
        const lbpPm = this.getLbpCashMethod();
        return this.getPmDifference(lbpPm);
    },

    getDifferenceCounter() {
        const usdPm = this.getUsdCashMethod();
        return this.getPmDifference(usdPm);
    },

    getDifference(paymentId) {
        const pm = this.allPaymentMethods.find((p) => p.id === paymentId) ||
                   this.props.non_cash_payment_methods?.find((p) => p.id === paymentId);
        if (pm) {
            return this.getPmDifference(pm);
        }
        if (!this.state.payments[paymentId]) {
            return 0;
        }
        const counted = this.state.payments[paymentId].counted;
        if (!this.env.utils.isValidFloat(counted)) {
            return NaN;
        }
        const expectedAmount = paymentId === this.props.default_cash_details?.id
            ? this.props.default_cash_details.amount
            : 0;

        return parseFloat(counted) - expectedAmount;
    },

    handleCashCountChange() {
        const lbpPm = this.getLbpCashMethod();
        const usdPm = this.getUsdCashMethod();
        const baseVal = this.env.utils.isValidFloat(this.state.counted_lbp)
            ? parseFloat(this.state.counted_lbp)
            : 0;
        const counterVal = this.env.utils.isValidFloat(this.state.counted_usd)
            ? parseFloat(this.state.counted_usd)
            : 0;

        if (lbpPm && this.state.payments[lbpPm.id]) {
            this.state.payments[lbpPm.id].counted = this.state.counted_lbp;
        }
        if (usdPm && this.state.payments[usdPm.id]) {
            this.state.payments[usdPm.id].counted = this.state.counted_usd;
        }

        const total = baseVal + this.pos.toBaseAmount(counterVal);
        const defaultId = this.props.default_cash_details?.id;
        if (defaultId && this.state.payments[defaultId]) {
            this.state.payments[defaultId].counted_base = this.state.counted_lbp;
            this.state.payments[defaultId].counted_counter = this.state.counted_usd;
            this.state.payments[defaultId].counted = this.env.utils.formatCurrency(total, false);
        }
    },

    autoFillCashLbp() {
        const lbpPm = this.getLbpCashMethod();
        const expected = (lbpPm?.expected_amount !== undefined) ? lbpPm.expected_amount : (this.props.expected_cash_base || 0);
        this.state.counted_lbp = expected.toString();
        this.handleCashCountChange();
    },

    autoFillCashUsd() {
        const usdPm = this.getUsdCashMethod();
        const expected = (usdPm?.expected_amount !== undefined) ? usdPm.expected_amount : (this.props.expected_cash_counter || 0);
        this.state.counted_usd = expected.toFixed(2);
        this.handleCashCountChange();
    },

    autoFillCashCount() {
        if (this.pos.showLbpDualCurrency) {
            this.autoFillCashLbp();
            this.autoFillCashUsd();
            return;
        }
        super.autoFillCashCount();
    },

    canConfirm() {
        if (this.pos.showLbpDualCurrency && this.pos.config.cash_control) {
            if (!this.env.utils.isValidFloat(this.state.counted_lbp) || !this.env.utils.isValidFloat(this.state.counted_usd)) {
                return false;
            }
            for (const pm of this.allPaymentMethods) {
                if (!pm.is_cash && pm.type === "bank") {
                    const val = this.state.payments[pm.id]?.counted;
                    if (val !== undefined && !this.env.utils.isValidFloat(val)) {
                        return false;
                    }
                }
            }
            return true;
        }
        return super.canConfirm();
    },

    getMaxDifference() {
        if (this.pos.showLbpDualCurrency && this.pos.config.cash_control) {
            const diffs = this.allPaymentMethods.map((pm) => {
                const diff = this.getPmDifference(pm);
                if (this.isCounterPm(pm)) {
                    return Math.abs(this.pos.toBaseAmount(diff));
                }
                return Math.abs(diff);
            });
            return Math.max(...diffs, 0);
        }
        return super.getMaxDifference();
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

        if (this.pos.config.cash_control) {
            const baseVal = this.env.utils.isValidFloat(this.state.counted_lbp)
                ? parseFloat(this.state.counted_lbp)
                : 0;
            const counterVal = this.env.utils.isValidFloat(this.state.counted_usd)
                ? parseFloat(this.state.counted_usd)
                : 0;
            const total = baseVal + this.pos.toBaseAmount(counterVal);

            const lbpPm = this.getLbpCashMethod();
            const usdPm = this.getUsdCashMethod();
            const countedCashPerMethod = {};
            if (lbpPm) {
                countedCashPerMethod[lbpPm.id] = baseVal;
            }
            if (usdPm) {
                countedCashPerMethod[usdPm.id] = counterVal;
            }

            const response = await this.pos.data.call(
                "pos.session",
                "post_closing_cash_details_split",
                [this.pos.session.id],
                {
                    counted_cash: total,
                    closing_cash_base: baseVal,
                    closing_cash_counter: counterVal,
                    counted_cash_per_method: countedCashPerMethod,
                }
            );

            if (!response.successful) {
                return this.handleClosingError(response);
            }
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
            const bankPaymentMethodDiffPairs = this.allPaymentMethods
                .filter((pm) => !pm.is_cash && pm.type == "bank")
                .map((pm) => [pm.id, this.getPmDifference(pm)]);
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
