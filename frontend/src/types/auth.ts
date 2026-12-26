export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  currency_code: string;
  timezone: string;
}

export interface PlantSummary {
  id: string;
  code: string;
  name: string;
  city: string;
}

export interface RoleAssignment {
  id: string;
  plant_id: string;
  plant_code: string;
  plant_name: string;
  role_code: string;
  role_name: string;
  is_active: boolean;
}

export interface CurrentUser {
  id: string;
  email: string;
  full_name: string;
  mfa_enabled: boolean;
  organization: OrganizationSummary | null;
  plants: PlantSummary[];
  assignments: RoleAssignment[];
  permissions: string[];
}

export interface PaginatedResponse<T> {
  count: number;
  next: string | null;
  previous: string | null;
  results: T[];
}

export interface AuditLogEntry {
  id: string;
  action: string;
  entity_type: string;
  entity_id: string;
  actor_email: string | null;
  actor_name: string | null;
  plant_code: string | null;
  request_id: string;
  ip_address: string | null;
  previous_values: Record<string, unknown>;
  new_values: Record<string, unknown>;
  reason: string;
  created_at: string;
}

export interface ManagedPlant {
  id: string;
  code: string;
  name: string;
  city: string;
  state: string;
  address: string;
  timezone: string;
  is_active: boolean;
}

export interface ManagedUser {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  mfa_enabled: boolean;
  assignments: RoleAssignment[];
  created_at: string;
}

export interface OrgSettings {
  id: string;
  organization_name: string;
  payable_day_policy: string;
  default_payable_days: number;
  payroll_policy_confirmed: boolean;
  weekly_off_paid: boolean;
  paid_holiday_paid: boolean;
  paid_leave_paid: boolean;
  unpaid_leave_deducted: boolean;
  half_day_deduction_factor: string;
  prorate_mid_month_join: boolean;
  prorate_mid_month_exit: boolean;
  salary_rounding_mode: string;
  google_drive_salary_slips_enabled: boolean;
  allow_unverified_driver_assignment: boolean;
  mfa_required_for_admin: boolean;
  allow_future_attendance: boolean;
  high_value_expense_threshold: string;
  high_value_payroll_threshold: string;
  low_stock_alert_enabled: boolean;
  reauth_window_seconds: number;
}
