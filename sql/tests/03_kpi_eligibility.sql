DO $test$
BEGIN
    IF EXISTS (
        SELECT 1 FROM analytics.v_current_fiscal
        WHERE (patient_service_operating_margin IS NOT NULL)
                  IS DISTINCT FROM COALESCE(net_patient_revenue > 0 AND operating_expenses >= 0, false)
           OR (bed_occupancy IS NOT NULL)
                  IS DISTINCT FROM COALESCE(available_bed_days > 0
                                            AND inpatient_days BETWEEN 0 AND available_bed_days, false)
           OR (total_cost_per_inpatient_day IS NOT NULL)
                  IS DISTINCT FROM COALESCE(total_costs >= 0 AND inpatient_days > 0
                                            AND (available_bed_days IS NULL OR inpatient_days <= available_bed_days), false)
           OR (total_cost_per_inpatient_discharge IS NOT NULL)
                  IS DISTINCT FROM COALESCE(total_costs >= 0 AND all_class_discharges > 0, false)
           OR patient_service_operating_margin IS DISTINCT FROM CASE
                  WHEN margin_eligible THEN (net_patient_revenue - operating_expenses) / net_patient_revenue
              END
           OR bed_occupancy IS DISTINCT FROM CASE
                  WHEN occupancy_eligible THEN inpatient_days / available_bed_days
              END
           OR total_cost_per_inpatient_day IS DISTINCT FROM CASE
                  WHEN cost_per_day_eligible THEN total_costs / inpatient_days
              END
           OR total_cost_per_inpatient_discharge IS DISTINCT FROM CASE
                  WHEN cost_per_discharge_eligible THEN total_costs / all_class_discharges
              END
    ) THEN
        RAISE EXCEPTION 'A fiscal KPI violates its source formula or eligibility rules';
    END IF;
    IF EXISTS (
        SELECT 1 FROM analytics.v_current_quality
        WHERE (score IS NOT NULL) <> (score_status = 'reported_numeric')
           OR (measure_id = 'OP_22' AND (score_unit <> 'fraction' OR score NOT BETWEEN 0 AND 1))
           OR (measure_id = 'OP_18B' AND (score_unit <> 'minutes' OR score < 0))
    ) THEN
        RAISE EXCEPTION 'A published quality KPI violates its declared unit, bounds or missingness status';
    END IF;
END;
$test$;
