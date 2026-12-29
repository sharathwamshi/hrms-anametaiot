import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import client from "../api/client";
import Badge from "./Badge";
import Loader from "./Loader";
import PayslipDetailModal from "./PayslipDetailModal";
import PayslipManagement from "./PayslipManagement";
import { PAYROLL_COMPANIES, PAYROLL_COMPANY_LABELS } from "../config/companies";
import { partitionEmployeesByExistingPayslip } from "../utils/salaryStructure";
import {
  DEFAULT_DEDUCTION_VISIBILITY,
  normalizeDeductionVisibility,
} from "../utils/payslipDeductions";
import SmartTable from "./SmartTable";

const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const PAYROLL_SECTIONS = [
  { id: "create-template", label: "Create template" },
  { id: "saved-templates", label: "Saved template" },
  { id: "published-payslips", label: "Published Payslips" },
];
const EARNINGS_FIELDS = [
  { name: "Basic", field: "basic_pct", unit: "%" },
  { name: "HRA", field: "hra_pct", unit: "%" },
  { name: "Special Allowance", field: "special_allowance_pct", unit: "%" },
  { name: "Other Allowance", field: "other_allowance_pct", unit: "%" },
  { name: "Transport Allowance", field: "transport_pct", unit: "%" },
];
const OPTIONAL_EARNINGS_FIELDS = [
  { key: "bonus", name: "Bonus" },
  { key: "incentives", name: "Incentives" },
  { key: "last_month_arrears", name: "Last Month Arrears" },
];
const EMPTY_OPTIONAL_EARNINGS = {
  bonus: { enabled: false, amount: "" },
  incentives: { enabled: false, amount: "" },
  last_month_arrears: { enabled: false, amount: "" },
};
const DEDUCTION_FIELDS = [
  { name: "Employee PF", field: "employee_pf_rate_pct", unit: "%", visibilityKey: "employee_pf" },
  { name: "Insurance", field: "insurance", unit: "₹", visibilityKey: "insurance" },
  { name: "Professional Tax", field: "professional_tax_flat", unit: "₹", visibilityKey: "professional_tax" },
  { name: "TDS", field: "tds_flat", unit: "₹", visibilityKey: "tds" },
  { name: "Employer PF", field: "employer_pf_rate_pct", unit: "%", visibilityKey: "employer_pf" },
  { name: "Absent", field: "absent", unit: "₹", visibilityKey: "absent" },
];
const getTemplateArrears = (template) => {
  if (Object.keys(template?.arrears_by_employee || {}).length > 0) {
    return template.arrears_by_employee;
  }
  if (template?.arrears_employee_id && template?.arrears_amount) {
    return {
      [String(template.arrears_employee_id)]: {
        description: template.arrears_description || "",
        amount: template.arrears_amount,
      },
    };
  }
  return {};
};
const getTemplateArrearsEmployeeIds = (template) => (
  Object.keys(getTemplateArrears(template)).map(Number)
);
const EMPTY_FORM = {
  name: "",
  description: "",
  company_name: "",
  basic_pct: 50,
  hra_pct: 20,
  special_allowance_pct: 20,
  other_allowance_pct: 10,
  transport_flat: 0,
  transport_pct: "",
  employee_pf_rate_pct: 0,
  employer_pf_rate_pct: 0,
  professional_tax_flat: 0,
  tds_flat: 0,
  insurance_months: [],
  insurance_amounts: {},
  deduction_visibility: { ...DEFAULT_DEDUCTION_VISIBILITY },
  optional_earnings: {
    ...EMPTY_OPTIONAL_EARNINGS,
    period_month: null,
    period_year: null,
  },
  include_arrears: false,
  arrears_employee_ids: [],
  arrears_by_employee: {},
};
const amount = (value) => `₹${Number(value || 0).toLocaleString("en-IN", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})}`;

export default function SalaryStructuresWorkspace({
  canGeneratePayslips = true,
  canEditPayslips = canGeneratePayslips,
  managerMode = false,
  initialSection,
  initialPayslipMonth,
  initialPayslipYear,
  onOpenContractPayroll,
}) {
  const navigate = useNavigate();
  const now = new Date();
  const applyCandidatesRequestId = useRef(0);
  const deductionMasterCheckbox = useRef(null);
  const publishingEmployeeIdsRef = useRef(new Set());
  const [activeSection, setActiveSection] = useState(
    PAYROLL_SECTIONS.some((section) => section.id === initialSection)
      ? initialSection
      : managerMode ? "saved-templates" : "create-template",
  );
  const [templates, setTemplates] = useState([]);
  const [assignedEmployees, setAssignedEmployees] = useState([]);
  const [loadingTemplates, setLoadingTemplates] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [editingTemplateId, setEditingTemplateId] = useState(null);
  const [form, setForm] = useState({ ...EMPTY_FORM });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [publishError, setPublishError] = useState("");
  const [publishNotice, setPublishNotice] = useState("");
  const [publishingTemplateId, setPublishingTemplateId] = useState(null);
  const [publishingEmployeeIds, setPublishingEmployeeIds] = useState(new Set());
  const [deletingTemplateId, setDeletingTemplateId] = useState(null);
  const [deletingPayslipId, setDeletingPayslipId] = useState(null);
  const [unassigningEmployeeId, setUnassigningEmployeeId] = useState(null);
  const [deleteError, setDeleteError] = useState("");
  const [deleteNotice, setDeleteNotice] = useState("");
  const [applyTemplate, setApplyTemplate] = useState(null);
  const [applyCandidates, setApplyCandidates] = useState([]);
  const [applyCandidatesLoading, setApplyCandidatesLoading] = useState(false);
  const [applyEmployeeSearch, setApplyEmployeeSearch] = useState("");
  const [applyEmployeeIds, setApplyEmployeeIds] = useState([]);
  const [applyBusy, setApplyBusy] = useState(false);
  const [applyError, setApplyError] = useState("");
  const [applyNotice, setApplyNotice] = useState("");
  const [payrollMonth, setPayrollMonth] = useState(now.getMonth() + 1);
  const [payrollYear, setPayrollYear] = useState(now.getFullYear());
  const [savedPayslipMonth, setSavedPayslipMonth] = useState(
    Number(initialPayslipMonth) >= 1 && Number(initialPayslipMonth) <= 12
      ? Number(initialPayslipMonth)
      : now.getMonth() + 1,
  );
  const [savedPayslipYear, setSavedPayslipYear] = useState(
    Number(initialPayslipYear) >= 2000 && Number(initialPayslipYear) <= 2200
      ? Number(initialPayslipYear)
      : now.getFullYear(),
  );
  const [savedTemplateCompany, setSavedTemplateCompany] = useState("");
  const [selectedSavedTemplateId, setSelectedSavedTemplateId] = useState("");
  const [savedTemplateSearch, setSavedTemplateSearch] = useState("");
  const [templatePayslips, setTemplatePayslips] = useState([]);
  const [loadingTemplatePayslips, setLoadingTemplatePayslips] = useState(false);
  const [templatePayslipError, setTemplatePayslipError] = useState("");
  const [selectedPayslip, setSelectedPayslip] = useState(null);
  const [editingManagerPayslip, setEditingManagerPayslip] = useState(null);
  const [managerLopDays, setManagerLopDays] = useState("");
  const [managerLopSaving, setManagerLopSaving] = useState(false);
  const [managerLopError, setManagerLopError] = useState("");
  const [managerLopNotice, setManagerLopNotice] = useState("");
  const [generationVersion, setGenerationVersion] = useState(0);
  const deductionVisibility = normalizeDeductionVisibility(form.deduction_visibility);
  const allDeductionsSelected = DEDUCTION_FIELDS.every(
    (item) => deductionVisibility[item.visibilityKey],
  );
  const someDeductionsSelected = DEDUCTION_FIELDS.some(
    (item) => deductionVisibility[item.visibilityKey],
  );

  useEffect(() => {
    if (PAYROLL_SECTIONS.some((section) => section.id === initialSection)) {
      setActiveSection(initialSection);
    }
    if (Number(initialPayslipMonth) >= 1 && Number(initialPayslipMonth) <= 12) {
      setSavedPayslipMonth(Number(initialPayslipMonth));
    }
    if (Number(initialPayslipYear) >= 2000 && Number(initialPayslipYear) <= 2200) {
      setSavedPayslipYear(Number(initialPayslipYear));
    }
  }, [initialSection, initialPayslipMonth, initialPayslipYear]);

  useEffect(() => {
    if (deductionMasterCheckbox.current) {
      deductionMasterCheckbox.current.indeterminate = (
        someDeductionsSelected && !allDeductionsSelected
      );
    }
  }, [allDeductionsSelected, someDeductionsSelected]);

  useEffect(() => {
    let active = true;
    Promise.all([
      client.get(managerMode ? "/payroll/manager/templates" : "/payroll/templates"),
      client.get(managerMode ? "/payroll/manager/people" : "/payroll/people"),
    ])
      .then(([templatesResponse, employeesResponse]) => {
        if (!active) return;
        setTemplates(templatesResponse.data);
        setAssignedEmployees(employeesResponse.data);
      })
      .catch((requestError) => {
        if (active) {
          setLoadError(requestError?.response?.data?.message || "Could not load salary templates.");
        }
      })
      .finally(() => {
        if (active) setLoadingTemplates(false);
      });
    return () => {
      active = false;
    };
  }, [managerMode]);

  useEffect(() => {
    if (activeSection !== "saved-templates") return undefined;
    let active = true;
    setLoadingTemplatePayslips(true);
    setTemplatePayslipError("");
    setTemplatePayslips([]);
    client.get(managerMode ? "/payroll/manager/payslips" : "/payroll/payslips", {
      params: { month: savedPayslipMonth, year: savedPayslipYear },
    })
      .then(({ data }) => {
        if (active) setTemplatePayslips(data);
      })
      .catch((requestError) => {
        if (active) {
          setTemplatePayslipError(
            requestError?.response?.data?.message || "Could not load payslips for this month.",
          );
        }
      })
      .finally(() => {
        if (active) setLoadingTemplatePayslips(false);
      });
    return () => {
      active = false;
    };
  }, [activeSection, savedPayslipMonth, savedPayslipYear, generationVersion, managerMode]);

  const updateForm = (field, value) => {
    setForm((current) => ({ ...current, [field]: value }));
  };

  const updateDeductionVisibility = (key, selected) => {
    setForm((current) => ({
      ...current,
      deduction_visibility: {
        ...normalizeDeductionVisibility(current.deduction_visibility),
        [key]: selected,
      },
    }));
  };

  const updateAllDeductionVisibility = (selected) => {
    setForm((current) => ({
      ...current,
      deduction_visibility: Object.fromEntries(
        Object.keys(DEFAULT_DEDUCTION_VISIBILITY).map((key) => [key, selected]),
      ),
    }));
  };

  const updateTemplateCompany = (companyName) => {
    setForm((current) => ({
      ...current,
      company_name: companyName,
      arrears_employee_ids: [],
      arrears_by_employee: {},
    }));
    setNotice("");
  };

  const updateOptionalEarning = (key, field, value) => {
    setForm((current) => ({
      ...current,
      optional_earnings: {
        ...current.optional_earnings,
        [key]: {
          ...current.optional_earnings[key],
          [field]: value,
        },
      },
    }));
    setNotice("");
  };

  const resetTemplateEditor = () => {
    setEditingTemplateId(null);
    setForm({ ...EMPTY_FORM });
    setError("");
    setNotice("");
  };

  const editTemplate = (template) => {
    const arrearsByEmployee = getTemplateArrears(template);
    const arrearsEmployeeIds = Object.keys(arrearsByEmployee);
    setActiveSection("create-template");
    setEditingTemplateId(template.id);
    const optionalPeriod = template.optional_earnings || {};
    if (optionalPeriod.period_month) setPayrollMonth(Number(optionalPeriod.period_month));
    else if (arrearsEmployeeIds.length && template.arrears_month) setPayrollMonth(Number(template.arrears_month));
    if (optionalPeriod.period_year) setPayrollYear(Number(optionalPeriod.period_year));
    else if (arrearsEmployeeIds.length && template.arrears_year) setPayrollYear(Number(template.arrears_year));
    setForm({
      ...EMPTY_FORM,
      ...template,
      optional_earnings: {
        ...EMPTY_OPTIONAL_EARNINGS,
        ...(template.optional_earnings || {}),
      },
      company_name: template.company_name || "",
      transport_pct: template.transport_pct ?? "",
      insurance_months: (template.insurance_months || []).map(Number),
      insurance_amounts: template.insurance_amounts || {},
      deduction_visibility: normalizeDeductionVisibility(template.deduction_visibility),
      include_arrears: arrearsEmployeeIds.length > 0,
      arrears_employee_ids: arrearsEmployeeIds.map(Number),
      arrears_by_employee: arrearsByEmployee,
    });
    setError("");
    setNotice("");
  };

  const publishEmployeesAndRefreshDrafts = async (employees, month, year) => {
    const employeeIds = employees.map((employee) => employee.id);
    employeeIds.forEach((employeeId) => publishingEmployeeIdsRef.current.add(employeeId));
    setPublishingEmployeeIds(new Set(publishingEmployeeIdsRef.current));
    try {
      const results = await Promise.allSettled(employees.map((employee) => (
        client.post(`/payroll/people/${employee.id}/salary-structure/publish`, { month, year })
      )));
      const published = [];
      const failed = [];
      let notificationsSent = 0;
      results.forEach((result, index) => {
        const employee = employees[index];
        if (result.status !== "fulfilled") {
          failed.push(employee.full_name);
          return;
        }
        published.push({
          id: employee.id,
          full_name: employee.full_name,
          salary_structure_published_at: result.value.data.published_at,
          salary_structure_published_by: result.value.data.published_by,
          salary_structure_publication_status: result.value.data.publication_status,
          draft_payslip: result.value.data.draft_payslip,
          draft_payslip_refreshed: result.value.data.draft_payslip_refreshed,
          draft_payslip_message: result.value.data.draft_payslip_message,
        });
        if (result.value.data.notification_sent) notificationsSent += 1;
      });

      setAssignedEmployees((current) => current.map((employee) => {
        const publication = published.find((item) => item.id === employee.id);
        return publication ? {
          ...employee,
          salary_structure_published_at: publication.salary_structure_published_at,
          salary_structure_published_by: publication.salary_structure_published_by,
          salary_structure_publication_status: publication.salary_structure_publication_status,
        } : employee;
      }));
      const refreshedPayslips = published
        .map((item) => item.draft_payslip)
        .filter(Boolean);
      if (refreshedPayslips.length > 0) {
        setTemplatePayslips((current) => current.map((payslip) => (
          refreshedPayslips.find((refreshed) => refreshed.id === payslip.id) || payslip
        )));
      }
      return { published, failed, refreshedPayslips, notificationsSent };
    } finally {
      employeeIds.forEach((employeeId) => publishingEmployeeIdsRef.current.delete(employeeId));
      setPublishingEmployeeIds(new Set(publishingEmployeeIdsRef.current));
    }
  };

  const saveTemplate = async (event) => {
    event.preventDefault();
    if (publishingEmployeeIdsRef.current.size > 0) return;
    setError("");
    setNotice("");
    setPublishError("");
    const invalidOptionalEarning = OPTIONAL_EARNINGS_FIELDS.some(({ key }) => {
      const component = form.optional_earnings?.[key] || {};
      return component.enabled && (
        String(component.amount ?? "").trim() === ""
        || !Number.isFinite(Number(component.amount))
        || Number(component.amount) < 0
      );
    });
    if (invalidOptionalEarning) {
      setError("Enter a valid non-negative amount for each enabled optional earning.");
      return;
    }
    if (form.include_arrears) {
      if (form.arrears_employee_ids.length === 0) {
        setError("Select at least one employee for arrears.");
        return;
      }
      const invalidArrears = form.arrears_employee_ids.some((employeeId) => {
        const arrears = form.arrears_by_employee[String(employeeId)] || {};
        return !arrears.description?.trim()
          || !Number.isFinite(Number(arrears.amount))
          || Number(arrears.amount) <= 0;
      });
      if (invalidArrears) {
        setError("Enter a description and a positive arrears amount for every selected employee.");
        return;
      }
    }
    setSaving(true);
    const isEditing = editingTemplateId !== null;
    const payload = {
      ...form,
      name: form.name.trim(),
      company_name: form.company_name,
      insurance_months: form.insurance_months.map(Number),
      insurance_amounts: Object.fromEntries(
        Object.entries(form.insurance_amounts || {}).filter(
          ([key]) => form.insurance_months.includes(Number(key)),
        ),
      ),
      deduction_visibility: normalizeDeductionVisibility(form.deduction_visibility),
      optional_earnings: {
        ...Object.fromEntries(OPTIONAL_EARNINGS_FIELDS.map(({ key }) => {
          const component = form.optional_earnings?.[key] || {};
          return [key, {
            enabled: Boolean(component.enabled),
            amount: component.amount === "" || component.amount == null ? 0 : component.amount,
          }];
        })),
        period_month: Number(payrollMonth),
        period_year: Number(payrollYear),
      },
      arrears_by_employee: form.include_arrears
        ? Object.fromEntries(form.arrears_employee_ids.map((employeeId) => {
          const arrears = form.arrears_by_employee[String(employeeId)];
          return [String(employeeId), {
            description: arrears.description.trim(),
            amount: arrears.amount,
          }];
        }))
        : {},
      arrears_employee_id: null,
      arrears_description: null,
      arrears_amount: null,
      arrears_month: form.include_arrears ? Number(form.arrears_month) : null,
      arrears_year: form.include_arrears ? Number(form.arrears_year) : null,
      earnings_confirmed: true,
      deductions_confirmed: true,
    };
    try {
      const { data } = isEditing
        ? await client.put(`/payroll/templates/${editingTemplateId}`, payload)
        : await client.post("/payroll/templates", payload);
      const assignedToUpdatedTemplate = isEditing
        ? assignedEmployees.filter(
          (employee) => employee.salary_structure?.salary_template_id === data.id,
        )
        : [];
      if (assignedToUpdatedTemplate.length > 0) {
        setAssignedEmployees((current) => current.map((employee) => (
          assignedToUpdatedTemplate.some((assigned) => assigned.id === employee.id)
            ? {
              ...employee,
              salary_structure_published_at: null,
              salary_structure_published_by: null,
              salary_structure_publication_status: null,
            }
            : employee
        )));
      }
      setTemplates((current) => {
        const byId = new Map(current.map((template) => [template.id, template]));
        byId.set(data.id, data);
        return [...byId.values()].sort((first, second) => (
          String(first.company_name || "").localeCompare(String(second.company_name || ""))
          || first.name.localeCompare(second.name)
        ));
      });
      if (isEditing) {
        const arrearsByEmployee = getTemplateArrears(data);
        const arrearsEmployeeIds = Object.keys(arrearsByEmployee);
        setForm({
          ...EMPTY_FORM,
          ...data,
          company_name: data.company_name || "",
          transport_pct: data.transport_pct ?? "",
          insurance_months: (data.insurance_months || []).map(Number),
          insurance_amounts: data.insurance_amounts || {},
          deduction_visibility: normalizeDeductionVisibility(data.deduction_visibility),
          include_arrears: arrearsEmployeeIds.length > 0,
          arrears_employee_ids: arrearsEmployeeIds.map(Number),
          arrears_by_employee: arrearsByEmployee,
        });
      } else {
        setEditingTemplateId(null);
        setForm({ ...EMPTY_FORM });
      }
      if (assignedToUpdatedTemplate.length > 0) {
        setPublishError("");
        const { published, failed, refreshedPayslips } = await publishEmployeesAndRefreshDrafts(
          assignedToUpdatedTemplate,
          savedPayslipMonth,
          savedPayslipYear,
        );
        const notRefreshedMessage = published
          .filter((employee) => !employee.draft_payslip_refreshed && employee.draft_payslip_message)
          .map((employee) => `${employee.full_name}: ${employee.draft_payslip_message}`)
          .join(" ");
        const notRefreshedSuffix = notRefreshedMessage ? ` ${notRefreshedMessage}` : "";
        setNotice(
          `Template "${data.name}" was saved and applied to ${published.length} assigned employee structure${published.length === 1 ? "" : "s"}. Refreshed ${refreshedPayslips.length} draft payslip PDF${refreshedPayslips.length === 1 ? "" : "s"} for ${MONTHS[savedPayslipMonth - 1]} ${savedPayslipYear}. Published payslips were left unchanged.${notRefreshedSuffix}`,
        );
        if (failed.length > 0) {
          setError(`Template saved, but changes could not be applied to: ${failed.join(", ")}.`);
        }
      } else {
        setNotice(`Template "${data.name}" ${isEditing ? "updated" : "created"} successfully.`);
      }
    } catch (requestError) {
      setError(requestError?.response?.data?.message || "Could not save this salary template.");
    } finally {
      setSaving(false);
    }
  };

  const publishTemplate = async (template) => {
    if (publishingEmployeeIdsRef.current.size > 0) return;
    const assigned = assignedEmployees.filter(
      (employee) => employee.salary_structure?.salary_template_id === template.id,
    );
    const toPublish = assigned.filter((employee) => !employee.salary_structure_published_at);
    setPublishError("");
    setPublishNotice("");
    if (assigned.length === 0) {
      setPublishError("Apply this template to employees before publishing it.");
      return;
    }
    if (toPublish.length === 0) {
      setPublishNotice(`All employees assigned to "${template.name}" are already published.`);
      return;
    }
    setPublishingTemplateId(template.id);
    try {
      const results = await Promise.allSettled(toPublish.map((employee) => (
        client.post(`/payroll/people/${employee.id}/salary-structure/publish`, {
          month: savedPayslipMonth,
          year: savedPayslipYear,
        })
      )));
      const published = [];
      const failed = [];
      let notificationsSent = 0;
      results.forEach((result, index) => {
        const employee = toPublish[index];
        if (result.status === "fulfilled") {
          published.push({
            id: employee.id,
            salary_structure_published_at: result.value.data.published_at,
            salary_structure_published_by: result.value.data.published_by,
            salary_structure_publication_status: result.value.data.publication_status,
            draft_payslip: result.value.data.draft_payslip,
          });
          if (result.value.data.notification_sent) notificationsSent += 1;
        } else {
          failed.push(employee.full_name);
        }
      });
      setAssignedEmployees((current) => current.map((employee) => {
        const publication = published.find((item) => item.id === employee.id);
        return publication ? {
          ...employee,
          salary_structure_published_at: publication.salary_structure_published_at,
          salary_structure_published_by: publication.salary_structure_published_by,
          salary_structure_publication_status: publication.salary_structure_publication_status,
        } : employee;
      }));
      const refreshedPayslips = published
        .map((item) => item.draft_payslip)
        .filter(Boolean);
      if (refreshedPayslips.length > 0) {
        setTemplatePayslips((current) => current.map((payslip) => (
          refreshedPayslips.find((refreshed) => refreshed.id === payslip.id) || payslip
        )));
      }
      setPublishNotice(
        `Published ${published.length} employee structure${published.length === 1 ? "" : "s"}; refreshed ${refreshedPayslips.length} draft payslip PDF${refreshedPayslips.length === 1 ? "" : "s"} for ${MONTHS[savedPayslipMonth - 1]} ${savedPayslipYear}. Push notifications sent to ${notificationsSent}.`,
      );
      if (failed.length > 0) {
        setPublishError(`Could not publish for: ${failed.join(", ")}.`);
      }
    } finally {
      setPublishingTemplateId(null);
    }
  };

  const publishEmployee = async (employee) => {
    if (
      publishingEmployeeIdsRef.current.has(employee.id)
      || publishingTemplateId !== null
      || deletingTemplateId !== null
    ) return;
    const currentStatus = employee.salary_structure_publication_status
      || (employee.salary_structure_published_at ? "Published" : "Pending");
    const isRepublishing = currentStatus === "Published" || currentStatus === "Republished";
    if (
      isRepublishing
      && !window.confirm(`Republish the latest salary structure for ${employee.full_name}?`)
    ) return;

    publishingEmployeeIdsRef.current.add(employee.id);
    setPublishingEmployeeIds(new Set(publishingEmployeeIdsRef.current));
    setPublishError("");
    setPublishNotice("");
    try {
      const { data } = await client.post(
        `/payroll/people/${employee.id}/salary-structure/publish`,
        { month: savedPayslipMonth, year: savedPayslipYear },
      );
      setAssignedEmployees((current) => current.map((item) => (
        item.id === employee.id
          ? {
            ...item,
            salary_structure_published_at: data.published_at,
            salary_structure_published_by: data.published_by,
            salary_structure_publication_status: data.publication_status,
          }
          : item
      )));
      if (data.draft_payslip) {
        setTemplatePayslips((current) => current.map((payslip) => (
          payslip.id === data.draft_payslip.id ? data.draft_payslip : payslip
        )));
      }
      setPublishNotice([
        `${employee.full_name}'s salary structure was ${data.republished ? "republished" : "published"}.`,
        data.draft_payslip_message,
      ].filter(Boolean).join(" "));
    } catch (requestError) {
      setPublishError(
        requestError?.response?.data?.message
        || `Could not publish the salary structure for ${employee.full_name}.`,
      );
    } finally {
      publishingEmployeeIdsRef.current.delete(employee.id);
      setPublishingEmployeeIds(new Set(publishingEmployeeIdsRef.current));
    }
  };

  const openApplyToEmployees = async (template) => {
    const requestId = ++applyCandidatesRequestId.current;
    const arrearsEmployeeIds = getTemplateArrearsEmployeeIds(template);
    setApplyTemplate(template);
    setApplyCandidates([]);
    setApplyCandidatesLoading(true);
    setApplyEmployeeSearch("");
    setApplyEmployeeIds([]);
    setApplyError("");
    setApplyNotice("");
    try {
      const { data } = await client.get("/payroll/people");
      if (requestId === applyCandidatesRequestId.current) {
        const candidates = data.filter(
          (employee) => employee.company_name === template.company_name
            && (arrearsEmployeeIds.length === 0 || arrearsEmployeeIds.includes(employee.id)),
        );
        setApplyCandidates(candidates);
        if (arrearsEmployeeIds.length > 0) {
          setApplyEmployeeIds(candidates
            .filter((employee) => Number(employee.annual_ctc) > 0)
            .map((employee) => employee.id));
        }
      }
    } catch (requestError) {
      if (requestId === applyCandidatesRequestId.current) {
        setApplyError(requestError?.response?.data?.message || "Could not load employees for this template.");
      }
    } finally {
      if (requestId === applyCandidatesRequestId.current) setApplyCandidatesLoading(false);
    }
  };

  const closeApplyModal = () => {
    if (applyBusy) return;
    applyCandidatesRequestId.current += 1;
    setApplyTemplate(null);
    setApplyCandidates([]);
    setApplyEmployeeIds([]);
    setApplyError("");
  };

  const toggleApplyEmployee = (employeeId) => {
    if (applyEmployeeIds.includes(employeeId)) {
      setApplyEmployeeIds((current) => current.filter((id) => id !== employeeId));
      setApplyError("");
      return;
    }
    if (applyEmployeeIds.length >= 200) {
      setApplyError("Select no more than 200 employees at a time.");
      return;
    }
    setApplyEmployeeIds((current) => [...current, employeeId]);
    setApplyError("");
  };

  const applySearchTerm = applyEmployeeSearch.trim().toLowerCase();
  const visibleApplyCandidates = applyCandidates.filter((employee) => (
    !applySearchTerm || [
      employee.full_name,
      employee.employee_code,
      employee.department,
      employee.salary_structure_name,
    ].some((value) => String(value || "").toLowerCase().includes(applySearchTerm))
  ));
  const eligibleVisibleApplyIds = visibleApplyCandidates
    .filter((employee) => Number(employee.annual_ctc) > 0)
    .map((employee) => employee.id);
  const allVisibleApplyEmployeesSelected = eligibleVisibleApplyIds.length > 0
    && eligibleVisibleApplyIds.every((id) => applyEmployeeIds.includes(id));
  const applyArrearsEmployeeIds = getTemplateArrearsEmployeeIds(applyTemplate);
  const hasApplyArrears = applyArrearsEmployeeIds.length > 0;
  const applyOptionalEarnings = applyTemplate?.optional_earnings || {};
  const hasApplyOptionalEarnings = OPTIONAL_EARNINGS_FIELDS.some(
    ({ key }) => applyOptionalEarnings[key]?.enabled,
  );
  const applyMonth = hasApplyOptionalEarnings && applyOptionalEarnings.period_month
    ? Number(applyOptionalEarnings.period_month)
    : hasApplyArrears ? Number(applyTemplate.arrears_month) : payrollMonth;
  const applyYear = hasApplyOptionalEarnings && applyOptionalEarnings.period_year
    ? Number(applyOptionalEarnings.period_year)
    : hasApplyArrears ? Number(applyTemplate.arrears_year) : payrollYear;

  const toggleVisibleApplyEmployees = () => {
    const next = allVisibleApplyEmployeesSelected
      ? applyEmployeeIds.filter((id) => !eligibleVisibleApplyIds.includes(id))
      : [...new Set([...applyEmployeeIds, ...eligibleVisibleApplyIds])];
    if (next.length > 200) {
      setApplyError("Select no more than 200 employees at a time.");
      return;
    }
    setApplyError("");
    setApplyEmployeeIds(next);
  };

  const applyStructureAndGenerate = async () => {
    if (!applyTemplate || applyEmployeeIds.length === 0) return;
    if (
      hasApplyArrears
      && applyEmployeeIds.some((employeeId) => !applyArrearsEmployeeIds.includes(employeeId))
    ) {
      setApplyError("This arrears template can only be applied to employees selected for arrears.");
      return;
    }
    const templateId = applyTemplate.id;
    const employeeIds = [...applyEmployeeIds];
    const targetMonth = applyMonth;
    const targetYear = applyYear;
    setApplyError("");
    setPublishError("");
    setApplyBusy(true);
    let structureApplied = false;
    try {
      const { data: coverage } = await client.get("/payroll/coverage", {
        params: {
          month: targetMonth,
          year: targetYear,
          company_name: applyTemplate.company_name,
        },
      });
      const { employeesWithPayslips, employeeIdsToGenerate } = partitionEmployeesByExistingPayslip(
        employeeIds,
        coverage.people,
      );

      await client.post(`/payroll/templates/${templateId}/assign`, {
        employee_ids: employeeIds,
      });
      structureApplied = true;
      setAssignedEmployees((current) => {
        const byId = new Map(current.map((employee) => [employee.id, employee]));
        applyCandidates
          .filter((employee) => employeeIds.includes(employee.id))
          .forEach((employee) => {
            const previousTemplateId = employee.salary_structure?.salary_template_id;
            byId.set(employee.id, {
              ...employee,
              salary_structure: {
                ...employee.salary_structure,
                salary_template_id: templateId,
                employee_overrides: previousTemplateId === templateId
                  ? employee.salary_structure?.employee_overrides || {}
                  : {},
              },
              salary_structure_name: applyTemplate.name,
              salary_structure_published_at: previousTemplateId === templateId
                ? employee.salary_structure_published_at
                : null,
              salary_structure_published_by: previousTemplateId === templateId
                ? employee.salary_structure_published_by
                : null,
              salary_structure_publication_status: previousTemplateId === templateId
                ? employee.salary_structure_publication_status
                : null,
            });
          });
        return [...byId.values()];
      });
      const selectedEmployees = applyCandidates.filter((employee) => employeeIds.includes(employee.id));
      const contractEmployeeIds = new Set(
          selectedEmployees.filter((employee) => employee.is_contract).map((employee) => employee.id),
      );
      const publication = await publishEmployeesAndRefreshDrafts(
          selectedEmployees,
          targetMonth,
          targetYear,
      );
      const regularEmployeeIdsToGenerate = employeeIdsToGenerate.filter(
          (employeeId) => !contractEmployeeIds.has(employeeId),
      );
      const successfullyPublishedIds = new Set(publication.published.map((employee) => employee.id));
      const contractEmployeeIdsToGenerate = employeeIdsToGenerate.filter(
          (employeeId) => (
            contractEmployeeIds.has(employeeId) && successfullyPublishedIds.has(employeeId)
          ),
      );
      let generatedRegularCount = 0;
      let generatedContractCount = 0;
      let contractGenerationSkipped = [];
      if (regularEmployeeIdsToGenerate.length > 0) {
          const { data } = await client.post("/payroll/generate-selected", {
          salary_template_id: templateId,
          company_name: applyTemplate.company_name,
          month: targetMonth,
          year: targetYear,
            user_ids: regularEmployeeIdsToGenerate,
        });
          generatedRegularCount = data.length;
      }
      if (contractEmployeeIdsToGenerate.length > 0) {
          const { data } = await client.post("/payroll/contract/generate", {
            month: targetMonth,
            year: targetYear,
            user_ids: contractEmployeeIdsToGenerate,
          });
          generatedContractCount = data.generated.length;
          contractGenerationSkipped = data.skipped;
      }
      if (
          generatedRegularCount > 0
          || generatedContractCount > 0
          || publication.refreshedPayslips.length > 0
      ) {
          setGenerationVersion((current) => current + 1);
      }
      setPayrollMonth(targetMonth);
      setPayrollYear(targetYear);
      const skippedMessage = employeesWithPayslips.length > 0
          ? ` Existing payslips were not duplicated; ${publication.refreshedPayslips.length} eligible draft PDF${publication.refreshedPayslips.length === 1 ? " was" : "s were"} refreshed. Published payslips were left unchanged.`
        : "";
      const generatedCount = generatedRegularCount + generatedContractCount;
      const generatedMessage = generatedCount > 0
          ? ` Generated ${generatedCount} draft payslip${generatedCount === 1 ? "" : "s"}.`
        : " No new payslips were generated.";
      const contractSkippedMessage = contractGenerationSkipped.length > 0
          ? ` Contract drafts not generated: ${contractGenerationSkipped.map((item) => `${item.full_name}: ${item.reason}`).join("; ")}.`
          : "";
      const publicationFailedMessage = publication.failed.length > 0
          ? ` Could not update structures for: ${publication.failed.join(", ")}.`
          : "";
      if (publication.failed.length > 0) {
          setPublishError(`Could not publish updated structures for: ${publication.failed.join(", ")}.`);
      }
      setApplyNotice(
          `Salary structure applied to ${employeeIds.length} employee${employeeIds.length === 1 ? "" : "s"}.${generatedMessage}${skippedMessage}${contractSkippedMessage}${publicationFailedMessage}`,
      );
      setApplyTemplate(null);
      setApplyCandidates([]);
      setApplyEmployeeIds([]);
    } catch (requestError) {
      const message = requestError?.response?.data?.message
        || "Could not apply the salary structure and generate payslips.";
      setApplyError(structureApplied
        ? `The structure was applied, but payslips were not generated: ${message}`
        : message);
    } finally {
      setApplyBusy(false);
    }
  };

  const assignedToTemplate = (templateId) => assignedEmployees.filter(
    (employee) => employee.salary_structure?.salary_template_id === templateId,
  );
  const savedTemplateOptions = templates.filter(
    (template) => !savedTemplateCompany || template.company_name === savedTemplateCompany,
  );
  const templateSearchTerm = savedTemplateSearch.trim().toLowerCase();
  const visibleTemplates = templates.filter((template) => {
    if (savedTemplateCompany && template.company_name !== savedTemplateCompany) return false;
    if (selectedSavedTemplateId && String(template.id) !== selectedSavedTemplateId) return false;
    if (!templateSearchTerm) return true;
    return [
      template.name,
      template.description,
      template.company_name,
      PAYROLL_COMPANY_LABELS[template.company_name],
      ...assignedToTemplate(template.id).map((employee) => employee.full_name),
    ].some((value) => String(value || "").toLowerCase().includes(templateSearchTerm));
  });
  const payslipsByEmployee = new Map(
    templatePayslips.map((payslip) => [Number(payslip.user_id), payslip]),
  );

  const deleteTemplate = async (template) => {
    const assigned = assignedToTemplate(template.id);
    if (assigned.length > 0) {
      setDeleteError("Unassign employees before deleting this template.");
      return;
    }
    if (!window.confirm(`Delete "${template.name}"? This cannot be undone.`)) return;

    setDeleteError("");
    setDeleteNotice("");
    setDeletingTemplateId(template.id);
    try {
      await client.delete(`/payroll/templates/${template.id}`);
      setTemplates((current) => current.filter((item) => item.id !== template.id));
      if (String(template.id) === selectedSavedTemplateId) setSelectedSavedTemplateId("");
      setDeleteNotice(`Template "${template.name}" was deleted.`);
      if (editingTemplateId === template.id) resetTemplateEditor();
    } catch (requestError) {
      setDeleteError(requestError?.response?.data?.message || "Could not delete this template.");
    } finally {
      setDeletingTemplateId(null);
    }
  };

  const deleteEmployeePayslip = async (employee, payslip) => {
    if (!["draft", "processed"].includes(payslip.status)) return;
    if (!window.confirm(`Delete ${employee.full_name}'s unpublished payslip? This cannot be undone.`)) return;

    setDeleteError("");
    setDeleteNotice("");
    setDeletingPayslipId(payslip.id);
    try {
      await client.delete(`/payroll/payslips/${payslip.id}`);
      setTemplatePayslips((current) => current.filter((item) => item.id !== payslip.id));
      setDeleteNotice(`${employee.full_name}'s unpublished payslip was deleted.`);
    } catch (requestError) {
      setDeleteError(requestError?.response?.data?.message || "Could not delete this unpublished payslip.");
    } finally {
      setDeletingPayslipId(null);
    }
  };

  const unassignEmployeeFromTemplate = async (template, employee) => {
    if (!window.confirm(
      `Unassign ${employee.full_name} from "${template.name}"? Existing payslips will be kept.`,
    )) return;

    setDeleteError("");
    setDeleteNotice("");
    setUnassigningEmployeeId(employee.id);
    try {
      await client.delete(`/payroll/templates/${template.id}/employees/${employee.id}`);
      setAssignedEmployees((current) => current.map((item) => (
        item.id === employee.id
          ? {
            ...item,
            salary_structure: item.salary_structure
              ? { ...item.salary_structure, salary_template_id: null }
              : item.salary_structure,
            salary_structure_published_at: null,
            salary_structure_published_by: null,
            salary_structure_publication_status: null,
          }
          : item
      )));
      setDeleteNotice(`${employee.full_name} was unassigned from "${template.name}". Existing payslips were kept.`);
    } catch (requestError) {
      setDeleteError(requestError?.response?.data?.message || "Could not unassign this employee from the template.");
    } finally {
      setUnassigningEmployeeId(null);
    }
  };

  const editPayslip = (payslip) => {
    if (managerMode) {
      setEditingManagerPayslip(payslip);
      setManagerLopDays(String(payslip.lop_days ?? 0));
      setManagerLopError("");
      setManagerLopNotice("");
      return;
    }
    navigate(`/payroll/manage/${payslip.id}/edit`, {
      state: {
        salaryStructureSection: "published-payslips",
        returnTo: {
          pathname: "/payroll",
          state: {
            salaryStructureSection: "saved-templates",
            savedPayslipMonth,
            savedPayslipYear,
          },
        },
      },
    });
  };

  const saveManagerLopDays = async (event) => {
    event.preventDefault();
    if (!editingManagerPayslip) return;
    const lopDays = Number(managerLopDays);
    if (!Number.isFinite(lopDays) || lopDays < 0) {
      setManagerLopError("Enter a valid non-negative LOP value.");
      return;
    }
    setManagerLopError("");
    setManagerLopSaving(true);
    try {
      const { data } = await client.put(
        `/payroll/manager/payslips/${editingManagerPayslip.id}/lop`,
        { lop_days: lopDays },
      );
      setTemplatePayslips((current) => current.map((payslip) => (
        payslip.id === data.id ? data : payslip
      )));
      setManagerLopNotice(`${data.employee_name || "Employee"}'s LOP days were updated.`);
      setEditingManagerPayslip(null);
    } catch (requestError) {
      setManagerLopError(
        requestError?.response?.data?.message || "Could not update this payslip's LOP days.",
      );
    } finally {
      setManagerLopSaving(false);
    }
  };

  const clearTemplateEditor = () => {
    setEditingTemplateId(null);
    setForm({ ...EMPTY_FORM });
    setError("");
    setNotice("");
  };

  return (
    <div className="salary-structures-workspace">
      <div className="tag-list section-gap">
        <div className="tag-list" role="tablist" aria-label="Payroll sections">
          {PAYROLL_SECTIONS.filter(
            (section) => (
              (!managerMode || section.id === "saved-templates")
              && (section.id !== "published-payslips" || canGeneratePayslips)
            ),
          ).map((section) => (
            <button
              key={section.id}
              id={`payroll-tab-${section.id}`}
              type="button"
              role="tab"
              aria-selected={activeSection === section.id}
              aria-controls="payroll-section-panel"
              className={`btn btn-sm ${activeSection === section.id ? "btn-primary" : "btn-outline"}`}
              onClick={() => setActiveSection(section.id)}
            >
              {section.label}
            </button>
          ))}
        </div>
      </div>

      <div
        id="payroll-section-panel"
        role="tabpanel"
        aria-labelledby={`payroll-tab-${activeSection}`}
        tabIndex={0}
      >
        {activeSection === "create-template" && (
          <section className="card section-gap">
            <div className="card-title-row">
              <div>
                <h2>Create template</h2>
                <p className="muted">Create a reusable salary template, then apply it to employees when you're ready.</p>
              </div>
              {editingTemplateId && (
                <button type="button" className="btn btn-sm btn-outline" onClick={clearTemplateEditor}>
                  Cancel edit
                </button>
              )}
            </div>
            {error && <div className="login-error section-gap" role="alert">{error}</div>}
            {notice && <div className="callout note section-gap" role="status">{notice}</div>}

            <form
              className="salary-structure-editor"
              onSubmit={saveTemplate}
              onChange={() => setNotice("")}
            >
              <div className="salary-template-period">
                <div className="form-field">
                  <label htmlFor="salary-template-payroll-month">Payroll month for payslip</label>
                  <select
                    id="salary-template-payroll-month"
                    value={payrollMonth}
                    onChange={(event) => setPayrollMonth(Number(event.target.value))}
                  >
                    {MONTHS.map((name, index) => <option key={name} value={index + 1}>{name}</option>)}
                  </select>
                </div>
                <div className="form-field">
                  <label htmlFor="salary-template-payroll-year">Payroll year</label>
                  <input
                    id="salary-template-payroll-year"
                    type="number"
                    min="2000"
                    max="2200"
                    value={payrollYear}
                    onChange={(event) => setPayrollYear(Number(event.target.value))}
                  />
                </div>
                <p className="muted">
                  Used for payslip generation. Optional earnings are paid only in this selected period.
                </p>
              </div>
              <div className="salary-template-identity">
                <div className="form-field">
                  <label htmlFor="salary-template-name">Template name</label>
                  <input
                    id="salary-template-name"
                    maxLength="100"
                    required
                    value={form.name}
                    onChange={(event) => updateForm("name", event.target.value)}
                    placeholder="Enter a template name"
                  />
                </div>
                <div className="form-field">
                  <label htmlFor="salary-template-company">Company</label>
                  <select
                    id="salary-template-company"
                    required
                    value={form.company_name}
                    onChange={(event) => updateTemplateCompany(event.target.value)}
                  >
                    <option value="">Select company</option>
                    {PAYROLL_COMPANIES.map((company) => (
                      <option key={company} value={company}>
                        {PAYROLL_COMPANY_LABELS[company] || company}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="form-field">
                  <label htmlFor="salary-template-description">Description (optional)</label>
                  <input
                    id="salary-template-description"
                    maxLength="255"
                    value={form.description || ""}
                    onChange={(event) => updateForm("description", event.target.value)}
                    placeholder="Add a short description"
                  />
                </div>
              </div>

              <div className="salary-structure-sections">
                <section className="salary-structure-section">
                  <h3>Earnings</h3>
                  <SmartTable className="data-table salary-structure-table" plain exportable={false}>
                    <thead><tr><th>Component</th><th>Input</th><th>MTD</th><th>YTD</th></tr></thead>
                    <tbody>
                      {EARNINGS_FIELDS.map((item) => (
                        <tr key={item.field}>
                          <td>{item.name}</td>
                          <td>
                            <div className="salary-structure-input-control">
                              <input
                                aria-label={`${item.name} ${item.unit === "%" ? "percentage" : "amount"}`}
                                type="number"
                                min="0"
                                max={item.unit === "%" ? "100" : undefined}
                                step="0.01"
                                value={form[item.field]}
                                onChange={(event) => updateForm(item.field, event.target.value)}
                              />
                              <span>{item.unit}</span>
                            </div>
                            {item.field === "transport_pct" && (
                              <small className="salary-structure-calculation">
                                Calculated as a percentage of Basic Salary.
                              </small>
                            )}
                          </td>
                          <td className="salary-structure-value"><strong>—</strong></td>
                          <td className="salary-structure-value"><strong>—</strong></td>
                        </tr>
                      ))}
                      {OPTIONAL_EARNINGS_FIELDS.map((item) => {
                        const component = form.optional_earnings?.[item.key] || {};
                        return (
                          <tr key={item.key}>
                            <td>
                              <label className="salary-earning-component-option">
                                <span>{item.name}</span>
                                <input
                                  type="checkbox"
                                  aria-label={`Include ${item.name} in payroll`}
                                  checked={Boolean(component.enabled)}
                                  onChange={(event) => updateOptionalEarning(
                                    item.key,
                                    "enabled",
                                    event.target.checked,
                                  )}
                                />
                              </label>
                            </td>
                            <td>
                              <div className="salary-structure-input-control">
                                <input
                                  aria-label={`${item.name} amount in rupees`}
                                  type="number"
                                  min="0"
                                  step="0.01"
                                  required={Boolean(component.enabled)}
                                  disabled={!component.enabled}
                                  value={component.amount ?? ""}
                                  onChange={(event) => updateOptionalEarning(
                                    item.key,
                                    "amount",
                                    event.target.value,
                                  )}
                                />
                                <span>₹</span>
                              </div>
                            </td>
                            <td className="salary-structure-value"><strong>—</strong></td>
                            <td className="salary-structure-value"><strong>—</strong></td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </SmartTable>
                </section>

                <section className="salary-structure-section">
                  <h3>Deductions</h3>
                  <SmartTable className="data-table salary-structure-table salary-structure-deductions-table" plain exportable={false}>
                    <thead><tr><th>Component</th><th>Input</th><th>MTD</th><th>YTD</th></tr></thead>
                    <tbody>
                      {DEDUCTION_FIELDS.map((item) => (
                        <tr key={item.field}>
                          <td>
                            <label className="salary-deduction-component-option">
                              <span>{item.name}</span>
                              <input
                                type="checkbox"
                                aria-label={`Show ${item.name} in payslips`}
                                checked={deductionVisibility[item.visibilityKey]}
                                onChange={(event) => updateDeductionVisibility(
                                  item.visibilityKey,
                                  event.target.checked,
                                )}
                              />
                            </label>
                          </td>
                          <td>
                            {item.field === "insurance" ? (
                              <div className="salary-structure-insurance-input">
                                <select
                                  aria-label="Insurance month"
                                  value={Number(form.insurance_months[0] || "")}
                                  onChange={(event) => {
                                    const month = Number(event.target.value);
                                    setForm((current) => ({
                                      ...current,
                                      insurance_months: month ? [month] : [],
                                      insurance_amounts: month
                                        ? { [String(month)]: current.insurance_amounts[String(month)] || "" }
                                        : {},
                                    }));
                                  }}
                                >
                                  <option value="">Not scheduled</option>
                                  <option value={1}>January</option>
                                  <option value={2}>February</option>
                                </select>
                                {Number(form.insurance_months[0]) > 0 && (
                                  <div className="salary-structure-input-control">
                                    <input
                                      aria-label="Insurance amount"
                                      type="number"
                                      min="0"
                                      step="0.01"
                                      value={form.insurance_amounts[String(form.insurance_months[0])] || ""}
                                      onChange={(event) => setForm((current) => ({
                                        ...current,
                                        insurance_amounts: {
                                          [String(current.insurance_months[0])]: event.target.value,
                                        },
                                      }))}
                                    />
                                    <span>₹</span>
                                  </div>
                                )}
                              </div>
                            ) : item.field === "absent" ? (
                              <span className="muted">Calculated from attendance</span>
                            ) : (
                              <div className="salary-structure-input-control">
                                <input
                                  aria-label={`${item.name} ${item.unit === "%" ? "percentage" : "amount"}`}
                                  type="number"
                                  min="0"
                                  max={item.unit === "%" ? "100" : undefined}
                                  step="0.01"
                                  value={form[item.field]}
                                  onChange={(event) => updateForm(item.field, event.target.value)}
                                />
                                <span>{item.unit}</span>
                              </div>
                            )}
                            {item.field === "insurance" && Number(form.insurance_months[0]) > 0 && (
                              <small className="salary-structure-calculation">
                                Deducted in {MONTHS[Number(form.insurance_months[0]) - 1]} only
                              </small>
                            )}
                          </td>
                          <td className="salary-structure-value"><strong>—</strong></td>
                          <td className="salary-structure-value"><strong>—</strong></td>
                        </tr>
                      ))}
                    </tbody>
                  </SmartTable>
                  <label className="salary-deduction-select-all">
                    <input
                      ref={deductionMasterCheckbox}
                      type="checkbox"
                      aria-label="Select All Deductions"
                      checked={allDeductionsSelected}
                      onChange={(event) => updateAllDeductionVisibility(event.target.checked)}
                    />
                    <span>Select All Deductions</span>
                  </label>
                </section>
              </div>

              <section className="salary-template-totals" aria-label="Salary totals">
                <div><span>Total Earnings</span><strong>—</strong></div>
                <div><span>Total Deductions</span><strong>—</strong></div>
                <div><span>Net Salary</span><strong>—</strong></div>
              </section>
              <p className="muted salary-template-calculation-note">
                MTD, YTD, and rupee totals are calculated for each employee from their Annual CTC when the template is applied.
              </p>
              <div className="payslip-editor-actions">
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  {saving ? "Saving..." : notice ? "Template Saved" : editingTemplateId ? "Update Template" : "Save Template"}
                </button>
                <button type="button" className="btn btn-outline" disabled={saving} onClick={resetTemplateEditor}>
                  Clear
                </button>
              </div>
            </form>
          </section>
        )}

        {activeSection === "saved-templates" && (
          <section className="card section-gap">
            <div className="card-title-row">
              <div>
                <h2>Saved Templates</h2>
                <p className="muted">
                  {managerMode
                    ? "View salary templates and payslips for your direct reports. You can update LOP days only."
                    : "Search by template, company, or employee. Select a period to see each employee's payslip."}
                </p>
              </div>
              {!managerMode && (
                <button
                  type="button"
                  className="btn btn-sm btn-primary"
                  onClick={() => {
                    resetTemplateEditor();
                    setActiveSection("create-template");
                  }}
                >
                  Create template
                </button>
              )}
            </div>
            <div className="form-grid section-gap saved-template-filters">
              <div className="form-field">
                <label htmlFor="saved-template-company">Company</label>
                <select
                  id="saved-template-company"
                  value={savedTemplateCompany}
                  onChange={(event) => {
                    setSavedTemplateCompany(event.target.value);
                    setSelectedSavedTemplateId("");
                  }}
                >
                  <option value="">All companies</option>
                  {PAYROLL_COMPANIES.map((company) => (
                    <option key={company} value={company}>{PAYROLL_COMPANY_LABELS[company]}</option>
                  ))}
                </select>
              </div>
              <div className="form-field">
                <label htmlFor="saved-template-select">Template</label>
                <select
                  id="saved-template-select"
                  value={selectedSavedTemplateId}
                  onChange={(event) => setSelectedSavedTemplateId(event.target.value)}
                >
                  <option value="">All templates</option>
                  {savedTemplateOptions.map((template) => (
                    <option key={template.id} value={String(template.id)}>{template.name}</option>
                  ))}
                </select>
              </div>
              <div className="form-field">
                <label htmlFor="saved-template-payslip-month">Payslip month</label>
                <select
                  id="saved-template-payslip-month"
                  value={savedPayslipMonth}
                  onChange={(event) => setSavedPayslipMonth(Number(event.target.value))}
                >
                  {MONTHS.map((name, index) => (
                    <option key={name} value={index + 1}>{name}</option>
                  ))}
                </select>
              </div>
              <div className="form-field">
                <label htmlFor="saved-template-payslip-year">Year</label>
                <input
                  id="saved-template-payslip-year"
                  type="number"
                  min="2000"
                  max="2200"
                  value={savedPayslipYear}
                  onChange={(event) => setSavedPayslipYear(Number(event.target.value))}
                />
              </div>
              <div className="form-field">
                <label htmlFor="saved-template-search">Search templates</label>
                <input
                  id="saved-template-search"
                  type="search"
                  value={savedTemplateSearch}
                  onChange={(event) => setSavedTemplateSearch(event.target.value)}
                  placeholder="Template, company, or employee"
                />
              </div>
            </div>
            {loadError && <div className="login-error section-gap" role="alert">{loadError}</div>}
            {publishError && <div className="login-error section-gap" role="alert">{publishError}</div>}
            {deleteError && <div className="login-error section-gap" role="alert">{deleteError}</div>}
            {templatePayslipError && <div className="login-error section-gap" role="alert">{templatePayslipError}</div>}
            {publishNotice && <div className="callout note section-gap" role="status">{publishNotice}</div>}
            {deleteNotice && <div className="callout note section-gap" role="status">{deleteNotice}</div>}
            {applyNotice && <div className="callout note section-gap" role="status">{applyNotice}</div>}
            {managerLopNotice && <div className="callout note section-gap" role="status">{managerLopNotice}</div>}
            {!loadingTemplates && templates.length > 0 && (
              <p className="muted salary-template-results-summary" aria-live="polite">
                Showing {visibleTemplates.length} of {templates.length} templates · Payslips for {MONTHS[savedPayslipMonth - 1]} {savedPayslipYear}
              </p>
            )}
            {loadingTemplates ? <Loader /> : templates.length === 0 ? (
              <p className="muted">
                {managerMode
                  ? "No saved templates are assigned to your direct reports."
                  : "No saved templates yet. Create a template to get started."}
              </p>
            ) : visibleTemplates.length === 0 ? (
              <div className="callout note" role="status">
                <span>No templates match the selected filters.</span>
                <button
                  type="button"
                  className="btn btn-sm btn-outline"
                  onClick={() => {
                    setSavedTemplateCompany("");
                    setSelectedSavedTemplateId("");
                    setSavedTemplateSearch("");
                  }}
                >
                  Clear filters
                </button>
              </div>
            ) : (
              <div className="table-wrap salary-saved-structures-wrap">
                <SmartTable className="data-table salary-saved-structures-table">
                  <thead>
                    <tr>
                      <th>Template</th>
                      <th>Company</th>
                      <th>Employees and payslips · {MONTHS[savedPayslipMonth - 1]} {savedPayslipYear}</th>
                      {!managerMode && <th>Actions</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {visibleTemplates.map((template) => {
                      const assigned = assignedToTemplate(template.id).sort(
                        (first, second) => String(first.full_name || "").localeCompare(String(second.full_name || "")),
                      );
                      const allPublished = assigned.length > 0
                        && assigned.every((employee) => employee.salary_structure_published_at);
                      const arrearsEmployeeIds = getTemplateArrearsEmployeeIds(template);
                      return (
                        <tr key={template.id}>
                          <td>
                            <strong>{template.name}</strong>
                            {template.description && (
                              <small className="salary-template-description">{template.description}</small>
                            )}
                            {arrearsEmployeeIds.length > 0 && (
                              <small className="salary-template-description">
                                Arrears for {arrearsEmployeeIds.map((employeeId) => (
                                  assignedEmployees.find((employee) => employee.id === employeeId)?.full_name
                                    || `employee ID ${employeeId}`
                                )).join(", ")}
                                {" · "}
                                {MONTHS[Number(template.arrears_month) - 1]} {template.arrears_year}
                              </small>
                            )}
                          </td>
                          <td>{PAYROLL_COMPANY_LABELS[template.company_name] || template.company_name || "Company not set"}</td>
                          <td>
                            {assigned.length === 0 ? (
                              <span className="muted">No employees assigned</span>
                            ) : (
                              <div className="salary-template-allocation-wrap">
                                <table
                                  className="salary-template-allocation-table"
                                  aria-label={`Employees allocated to ${template.name}`}
                                >
                                  <thead>
                                    <tr>
                                      <th>Employee Name</th>
                                      <th>Employee ID</th>
                                      <th>Company</th>
                                      <th>Salary Structure Status</th>
                                      <th>Action</th>
                                    </tr>
                                  </thead>
                                  <tbody>
                                    {assigned.map((employee) => {
                                      const payslip = payslipsByEmployee.get(Number(employee.id));
                                      const canShowPayslipActions = (
                                        !loadingTemplatePayslips && !templatePayslipError && Boolean(payslip)
                                      );
                                      const canDeleteEmployeePayslip = (
                                        canShowPayslipActions
                                        && !managerMode
                                        && canGeneratePayslips
                                        && ["draft", "processed"].includes(payslip.status)
                                      );
                                      const publicationStatus = employee.salary_structure_publication_status
                                        || (employee.salary_structure_published_at ? "Published" : "Pending");
                                      const isPublished = (
                                        publicationStatus === "Published" || publicationStatus === "Republished"
                                      );
                                      const isPublishing = publishingEmployeeIds.has(employee.id);
                                      return (
                                        <tr key={employee.id}>
                                          <td><strong>{employee.full_name}</strong></td>
                                          <td>{employee.employee_code || "—"}</td>
                                          <td>{PAYROLL_COMPANY_LABELS[employee.company_name] || employee.company_name || "—"}</td>
                                          <td>
                                            <span
                                              className={isPublished ? "badge badge-success" : "chip orange"}
                                              title="Salary structure publication status; payslip status appears in the action column."
                                            >
                                              {publicationStatus}
                                            </span>
                                          </td>
                                          <td>
                                            <div className="salary-template-employee-payslip-details">
                                              {!managerMode && canGeneratePayslips && (
                                                <button
                                                  type="button"
                                                  className={`btn btn-sm ${isPublished ? "btn-outline" : "btn-primary"}`}
                                                  onClick={() => publishEmployee(employee)}
                                                  disabled={
                                                    isPublishing
                                                    || publishingTemplateId !== null
                                                    || deletingTemplateId !== null
                                                    || unassigningEmployeeId === employee.id
                                                  }
                                                >
                                                  {isPublishing ? "Publishing..." : isPublished ? "Republish" : "Publish"}
                                                </button>
                                              )}
                                              {loadingTemplatePayslips ? (
                                                <span className="muted">Loading payslip...</span>
                                              ) : templatePayslipError ? (
                                                <span className="muted">Payslip unavailable</span>
                                              ) : payslip ? (
                                                <div className="salary-template-employee-payslip-summary">
                                                  <Badge status={payslip.status} />
                                                  <span>Net {amount(payslip.net_pay)}</span>
                                                </div>
                                              ) : (
                                                <span className="chip orange">Not generated</span>
                                              )}
                                              {(canShowPayslipActions
                                                || (!managerMode && canGeneratePayslips)
                                                || (employee.is_contract && onOpenContractPayroll)) && (
                                                <div className="salary-template-employee-payslip-actions">
                                                  {!payslip && employee.is_contract && onOpenContractPayroll && (
                                                    <button
                                                      type="button"
                                                      className="btn btn-sm btn-outline"
                                                      onClick={() => onOpenContractPayroll(
                                                        savedPayslipMonth,
                                                        savedPayslipYear,
                                                      )}
                                                    >
                                                      Open Contract Payroll
                                                    </button>
                                                  )}
                                                  {canShowPayslipActions && (
                                                    <>
                                                      <button
                                                        type="button"
                                                        className="btn btn-sm btn-outline"
                                                        onClick={() => setSelectedPayslip(payslip)}
                                                      >
                                                        View payslip
                                                      </button>
                                                      {canEditPayslips
                                                        && ["draft", "processed", "published", "updated"].includes(payslip.status)
                                                        && !payslip.pdf_is_uploaded && (
                                                        <button
                                                          type="button"
                                                          className="btn btn-sm btn-outline"
                                                          onClick={() => editPayslip(payslip)}
                                                        >
                                                          {managerMode ? "Edit Absent Days" : "Edit payslip"}
                                                        </button>
                                                      )}
                                                    </>
                                                  )}
                                                  {canDeleteEmployeePayslip && (
                                                    <button
                                                      type="button"
                                                      className="btn btn-sm btn-outline"
                                                      onClick={() => deleteEmployeePayslip(employee, payslip)}
                                                      disabled={deletingPayslipId === payslip.id}
                                                    >
                                                      {deletingPayslipId === payslip.id ? "Deleting..." : "Delete payslip"}
                                                    </button>
                                                  )}
                                                  {!managerMode && canGeneratePayslips && (
                                                    <button
                                                      type="button"
                                                      className="btn btn-sm btn-outline"
                                                      onClick={() => unassignEmployeeFromTemplate(template, employee)}
                                                      disabled={unassigningEmployeeId === employee.id}
                                                    >
                                                      {unassigningEmployeeId === employee.id ? "Unassigning..." : "Unassign"}
                                                    </button>
                                                  )}
                                                </div>
                                              )}
                                            </div>
                                          </td>
                                        </tr>
                                      );
                                    })}
                                  </tbody>
                                </table>
                              </div>
                            )}
                          </td>
                          {!managerMode && <td>
                            <div className="salary-saved-structure-actions">
                              <button
                                type="button"
                                className="btn btn-sm btn-outline"
                                onClick={() => editTemplate(template)}
                                disabled={deletingTemplateId !== null}
                              >
                                Edit
                              </button>
                              {canGeneratePayslips && (
                                <button
                                  type="button"
                                  className="btn btn-sm btn-outline"
                                  onClick={() => openApplyToEmployees(template)}
                                  disabled={!template.company_name || deletingTemplateId !== null}
                                >
                                  Apply to Employees
                                </button>
                              )}
                              {allPublished ? (
                                <span className="badge badge-success">All Structures Published</span>
                              ) : (
                                <button
                                  type="button"
                                  className="btn btn-sm btn-primary"
                                  onClick={() => publishTemplate(template)}
                                  disabled={
                                    assigned.length === 0
                                    || publishingTemplateId !== null
                                    || publishingEmployeeIds.size > 0
                                    || deletingTemplateId !== null
                                  }
                                  title={assigned.length === 0 ? "Apply this template to employees first" : ""}
                                >
                                  {publishingTemplateId === template.id ? "Publishing..." : "Publish Structure"}
                                </button>
                              )}
                              <button
                                type="button"
                                className="btn btn-sm btn-outline"
                                onClick={() => deleteTemplate(template)}
                                disabled={assigned.length > 0 || deletingTemplateId !== null || publishingTemplateId !== null}
                                title={assigned.length > 0 ? "Unassign employees before deleting this template" : ""}
                              >
                                {deletingTemplateId === template.id ? "Deleting..." : "Delete"}
                              </button>
                            </div>
                          </td>}
                        </tr>
                      );
                    })}
                  </tbody>
                </SmartTable>
              </div>
            )}
          </section>
        )}

        {activeSection === "published-payslips" && canGeneratePayslips && (
          <section className="card section-gap">
            <div className="card-title-row">
              <div>
                <h2>Published Payslips</h2>
                <p className="muted">
                  Published payslips across all payroll periods, listed separately by employee.
                </p>
              </div>
            </div>
            <div className="salary-monthly-generation">
              <span className="muted">
                Drafts appear here with an individual Publish Payslip action. Publishing one employee does not publish the others.
              </span>
            </div>
            <PayslipManagement
              key={`published-${generationVersion}`}
              embedded
              simple
              includeAllStatuses
              allPeriods
            />
          </section>
        )}
      </div>

      {applyTemplate && (
        <div className="modal-overlay" onClick={closeApplyModal}>
          <section
            className="modal-box salary-apply-structure-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="salary-apply-structure-title"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="salary-apply-structure-header">
              <div>
                <h3 id="salary-apply-structure-title">Apply to Employees</h3>
                <p className="muted">
                  {applyTemplate.name} · {PAYROLL_COMPANY_LABELS[applyTemplate.company_name] || applyTemplate.company_name}
                </p>
              </div>
              <button
                type="button"
                className="salary-employee-search-clear"
                aria-label="Close apply-to-employees dialog"
                title="Close"
                onClick={closeApplyModal}
                disabled={applyBusy}
              >
                &times;
              </button>
            </div>
            {applyError && <div className="login-error section-gap" role="alert">{applyError}</div>}
            <p className="muted salary-apply-period-note">
              Payslips will be generated for {MONTHS[applyMonth - 1]} {applyYear}.
              {hasApplyArrears && " This template includes separate arrears for the selected employees and period only."}
            </p>
            <div className="form-field salary-apply-employee-search">
              <label htmlFor="apply-employee-search">Search employees by name, ID, or department</label>
              <input
                id="apply-employee-search"
                type="search"
                value={applyEmployeeSearch}
                onChange={(event) => setApplyEmployeeSearch(event.target.value)}
                placeholder="Search employees"
                disabled={applyCandidatesLoading || applyBusy}
              />
            </div>
            <div className="salary-apply-employee-toolbar">
              <span className="muted">
                {applyEmployeeIds.length} selected · {MONTHS[applyMonth - 1]} {applyYear}
              </span>
              <button
                type="button"
                className="btn btn-sm btn-outline"
                onClick={toggleVisibleApplyEmployees}
                disabled={applyCandidatesLoading || applyBusy || eligibleVisibleApplyIds.length === 0}
              >
                {allVisibleApplyEmployeesSelected ? "Deselect visible" : "Select visible"}
              </button>
            </div>
            <div className="salary-apply-employee-list" role="group" aria-label="Employees to apply this template to">
              {applyCandidatesLoading ? (
                <Loader />
              ) : visibleApplyCandidates.length === 0 ? (
                <p className="muted salary-apply-empty">
                  {applyCandidates.length === 0
                    ? "No active employees are available in this company."
                    : "No employees match this search."}
                </p>
              ) : visibleApplyCandidates.map((employee) => {
                const hasCtc = Number(employee.annual_ctc) > 0;
                const currentTemplateId = employee.salary_structure?.salary_template_id;
                const replacingStructure = currentTemplateId && currentTemplateId !== applyTemplate.id;
                return (
                  <label className="salary-apply-employee-option" key={employee.id}>
                    <input
                      type="checkbox"
                      checked={applyEmployeeIds.includes(employee.id)}
                      onChange={() => toggleApplyEmployee(employee.id)}
                      disabled={!hasCtc || applyBusy}
                    />
                    <span className="salary-apply-employee-details">
                      <strong>{employee.full_name}</strong>
                      <small>
                        {employee.employee_code || "No employee ID"} · {employee.department || "No department"}
                        {replacingStructure
                          ? ` · Replaces ${employee.salary_structure_name || "current template"}`
                          : ""}
                      </small>
                    </span>
                    <span className="salary-apply-employee-ctc">
                      {hasCtc ? amount(employee.annual_ctc) : "CTC not set"}
                    </span>
                  </label>
                );
              })}
            </div>
            {applyEmployeeIds.length > 200 && (
              <div className="login-error" role="alert">Select no more than 200 employees at a time.</div>
            )}
            <div className="callout warn salary-apply-warning">
              Applying a different template keeps each employee's Annual CTC but resets their individual salary overrides.
              Payslips are generated as drafts. They appear in Published Payslips, where each employee's payslip can be published separately.
            </div>
            <div className="payslip-editor-actions">
              <button type="button" className="btn btn-outline" onClick={closeApplyModal} disabled={applyBusy}>
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-primary"
                onClick={applyStructureAndGenerate}
                disabled={applyBusy || applyCandidatesLoading || applyEmployeeIds.length === 0 || applyEmployeeIds.length > 200}
              >
                {applyBusy ? "Applying and generating..." : "Apply & Generate Draft Payslips"}
              </button>
            </div>
          </section>
        </div>
      )}
      {editingManagerPayslip && (
        <div
          className="modal-overlay"
          onClick={() => {
            if (!managerLopSaving) setEditingManagerPayslip(null);
          }}
        >
          <section
            className="modal-box salary-apply-structure-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="manager-lop-edit-title"
            onClick={(event) => event.stopPropagation()}
          >
            <div className="salary-apply-structure-header">
              <div>
                <h3 id="manager-lop-edit-title">Edit Absent Days</h3>
                <p className="muted">
                  {editingManagerPayslip.employee_name} · {MONTHS[editingManagerPayslip.month - 1]} {editingManagerPayslip.year}
                </p>
              </div>
              <button
                type="button"
                className="salary-employee-search-clear"
                aria-label="Close LOP editor"
                title="Close"
                onClick={() => setEditingManagerPayslip(null)}
                disabled={managerLopSaving}
              >
                &times;
              </button>
            </div>
            {managerLopError && <div className="login-error section-gap" role="alert">{managerLopError}</div>}
            <form onSubmit={saveManagerLopDays}>
              <div className="form-field">
                <label htmlFor="manager-lop-days">Absent Days (LOP)</label>
                <input
                  id="manager-lop-days"
                  type="number"
                  min="0"
                  max={Math.min(
                    Number(editingManagerPayslip.total_working_days || 0),
                    new Date(editingManagerPayslip.year, editingManagerPayslip.month, 0).getDate(),
                  )}
                  step="0.01"
                  value={managerLopDays}
                  onChange={(event) => setManagerLopDays(event.target.value)}
                  required
                />
              </div>
              <p className="muted">
                The Absent deduction and paid days are recalculated automatically.
              </p>
              <div className="payslip-editor-actions">
                <button
                  type="button"
                  className="btn btn-outline"
                  onClick={() => setEditingManagerPayslip(null)}
                  disabled={managerLopSaving}
                >
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={managerLopSaving}>
                  {managerLopSaving ? "Saving..." : "Save LOP"}
                </button>
              </div>
            </form>
          </section>
        </div>
      )}
      {selectedPayslip && (
        <PayslipDetailModal
          payslip={selectedPayslip}
          onClose={() => setSelectedPayslip(null)}
        />
      )}
    </div>
  );
}
