import React, { useCallback, useEffect, useState } from 'react';
import { UserCog, Search, RefreshCw, Trash2, Mail, Phone } from 'lucide-react';
import { userAPI } from '../../services/api';
import { useAuth } from '../../context/AuthContext';
import { useLanguage } from '../../context/LanguageContext';
import PageHeader from '../../components/common/PageHeader';
import EmptyState from '../../components/common/EmptyState';
import toast, { toastError } from '../../utils/toast';
import { formatDate } from '../../utils/datetime';

const ROLE_BADGE = {
  public_user:          'bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-300',
  volunteer:            'bg-green-100 dark:bg-green-900/30 text-green-700 dark:text-green-400',
  government_authority: 'bg-blue-100 dark:bg-blue-900/30 text-blue-700 dark:text-blue-400',
};

const ROLE_FILTERS = ['all', 'public_user', 'volunteer', 'government_authority'];

export default function UserManagement() {
  const { can } = useAuth();
  const { t } = useLanguage();
  const canDelete = can('users.delete');

  const [users, setUsers]       = useState([]);
  const [total, setTotal]       = useState(0);
  const [loading, setLoading]   = useState(true);
  const [search, setSearch]     = useState('');
  const [roleFilter, setRoleFilter] = useState('all');
  const [deletingId, setDeletingId] = useState(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = { limit: 200 };
      if (roleFilter !== 'all') params.role = roleFilter;
      const res = await userAPI.getAll(params);
      setUsers(res.data?.users || []);
      setTotal(res.data?.total ?? 0);
    } catch (err) {
      toastError(err);
    } finally {
      setLoading(false);
    }
  }, [roleFilter]);

  useEffect(() => { load(); }, [load]);

  const handleDelete = async (user) => {
    if (!window.confirm(t('user_mgmt_delete_confirm', { name: user.full_name }))) return;
    setDeletingId(user.id);
    try {
      await userAPI.deleteUser(user.id);
      toast.success(t('user_mgmt_deleted', { name: user.full_name }));
      await load();
    } catch (err) {
      toastError(err);
    } finally {
      setDeletingId(null);
    }
  };

  const needle = search.trim().toLowerCase();
  const filtered = users.filter(
    (u) => !needle ||
      u.full_name?.toLowerCase().includes(needle) ||
      u.email?.toLowerCase().includes(needle) ||
      u.city?.toLowerCase().includes(needle),
  );

  const stats = [
    { labelKey: 'user_mgmt_stat_total',   value: total,                                                    cls: 'bg-slate-100 dark:bg-slate-700 text-slate-700 dark:text-slate-300' },
    { labelKey: 'user_mgmt_stat_active',  value: users.filter((u) => u.is_active).length,                 cls: 'bg-green-100 dark:bg-green-900/30 text-green-700 dark:text-green-400' },
    { labelKey: 'user_mgmt_stat_verified',value: users.filter((u) => u.is_verified).length,               cls: 'bg-blue-100 dark:bg-blue-900/30 text-blue-700 dark:text-blue-400' },
    { labelKey: 'user_mgmt_stat_public',  value: users.filter((u) => u.role === 'public_user').length,    cls: 'bg-amber-100 dark:bg-amber-900/30 text-amber-700 dark:text-amber-400' },
  ];

  const roleLabelKey = {
    public_user:          'user_mgmt_role_public',
    volunteer:            'user_mgmt_role_volunteer',
    government_authority: 'user_mgmt_role_government',
  };

  const columns = [
    'user_mgmt_col_user',
    'user_mgmt_col_role',
    'user_mgmt_col_status',
    'user_mgmt_col_joined',
    ...(canDelete ? ['user_mgmt_col_actions'] : []),
  ];

  return (
    <div className="page-container">
      <PageHeader
        icon={UserCog}
        iconClass="text-indigo-500"
        title={t('user_mgmt_title')}
        subtitle={t('user_mgmt_subtitle')}
      />

      {/* Stats */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        {stats.map((s) => (
          <div key={s.labelKey} className={`rounded-2xl p-4 ${s.cls}`}>
            <p className="text-2xl font-bold">{loading ? '—' : (s.value ?? '—')}</p>
            <p className="text-sm">{t(s.labelKey)}</p>
          </div>
        ))}
      </div>

      {/* Filters */}
      <div className="glass-card p-4 mb-4 flex flex-wrap gap-3 items-center">
        <div className="relative flex-1 min-w-48">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" aria-hidden="true" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t('user_mgmt_search')}
            aria-label={t('user_mgmt_search')}
            className="input-base pl-9"
          />
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label={t('user_mgmt_col_role')}>
          {ROLE_FILTERS.map((r) => (
            <button
              key={r}
              type="button"
              aria-pressed={roleFilter === r}
              onClick={() => setRoleFilter(r)}
              className={`px-3 py-2 rounded-xl text-xs font-medium transition-all ${
                roleFilter === r ? 'bg-blue-600 text-white' : 'bg-slate-100 dark:bg-slate-700 text-slate-600 dark:text-slate-400'
              }`}
            >
              {r === 'all' ? t('filter_all') : t(roleLabelKey[r])}
            </button>
          ))}
        </div>
        <button type="button" onClick={load} className="btn-outline py-2 px-3 text-xs">
          <RefreshCw className="w-3 h-3" aria-hidden="true" /> {t('action_refresh')}
        </button>
      </div>

      {/* Table */}
      <div className="glass-card overflow-hidden">
        <div className="table-container">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 dark:bg-slate-700/50">
              <tr>
                {columns.map((h) => (
                  <th key={h} scope="col" className="text-left px-4 py-3 text-xs font-medium text-slate-500 uppercase tracking-wide whitespace-nowrap">
                    {t(h)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-700/50">
              {loading ? (
                Array.from({ length: 5 }).map((_, i) => (
                  <tr key={i}>
                    <td colSpan={columns.length} className="p-4">
                      <div className="skeleton h-8 rounded" />
                    </td>
                  </tr>
                ))
              ) : filtered.length === 0 ? (
                <tr>
                  <td colSpan={columns.length}>
                    <EmptyState icon={UserCog} title={t('user_mgmt_none')} compact />
                  </td>
                </tr>
              ) : (
                filtered.map((u) => (
                  <tr key={u.id} className="hover:bg-slate-50 dark:hover:bg-slate-700/30 transition-colors">
                    {/* User */}
                    <td className="px-4 py-3">
                      <p className="font-medium text-slate-800 dark:text-slate-200">{u.full_name}</p>
                      <p className="text-xs text-slate-500 flex items-center gap-1">
                        <Mail className="w-3 h-3" aria-hidden="true" /> {u.email}
                      </p>
                      {u.phone && (
                        <p className="text-xs text-slate-400 flex items-center gap-1">
                          <Phone className="w-3 h-3" aria-hidden="true" /> {u.phone}
                        </p>
                      )}
                    </td>
                    {/* Role */}
                    <td className="px-4 py-3">
                      <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium ${ROLE_BADGE[u.role] || ROLE_BADGE.public_user}`}>
                        {t(roleLabelKey[u.role]) || u.role}
                      </span>
                    </td>
                    {/* Status */}
                    <td className="px-4 py-3">
                      <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium ${u.is_active ? 'bg-green-100 dark:bg-green-900/30 text-green-700 dark:text-green-400' : 'bg-red-100 dark:bg-red-900/30 text-red-600 dark:text-red-400'}`}>
                        {u.is_active ? t('user_mgmt_status_active') : t('user_mgmt_status_inactive')}
                      </span>
                    </td>
                    {/* Joined */}
                    <td className="px-4 py-3 text-xs text-slate-500 whitespace-nowrap">
                      {formatDate(u.created_at)}
                    </td>
                    {/* Actions — only super_admin sees this column */}
                    {canDelete && (
                      <td className="px-4 py-3">
                        <button
                          type="button"
                          disabled={deletingId === u.id}
                          onClick={() => handleDelete(u)}
                          aria-label={t('action_delete')}
                          className="inline-flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-red-50 dark:bg-red-900/20 text-red-600 dark:text-red-400 hover:bg-red-100 dark:hover:bg-red-900/40 disabled:opacity-50 transition-colors"
                        >
                          <Trash2 className="w-3.5 h-3.5" aria-hidden="true" />
                          {t('action_delete')}
                        </button>
                      </td>
                    )}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
