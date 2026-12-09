import React, { useEffect, useRef, useState } from 'react';
import { getAllRequests, getRequest } from '../../api/requests';
import { MaintenanceRequest } from '../../types';
import DataTable from '../../components/DataTable';
import StatusBadge from '../../components/StatusBadge';
import PriorityBadge from '../../components/PriorityBadge';
import PageHeader from '../../components/PageHeader';
import SearchBar from '../../components/SearchBar';
import Modal from '../../components/Modal';
import { useSearchParams } from 'react-router-dom';
import { useToast } from '../../contexts/ToastContext';
import { getUploadUrl } from '../../api/client';

const RequestHistory = () => {
  const [requests, setRequests] = useState<MaintenanceRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [selectedReq, setSelectedReq] = useState<MaintenanceRequest | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const detailRequestId = useRef<number | null>(null);
  const [searchParams, setSearchParams] = useSearchParams();
  const { addToast } = useToast();

  const refreshRequests = () => {
    getAllRequests()
      .then(setRequests)
      .catch(console.error)
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    refreshRequests();
    const intervalId = window.setInterval(refreshRequests, 30000);
    window.addEventListener('focus', refreshRequests);
    return () => {
      window.clearInterval(intervalId);
      window.removeEventListener('focus', refreshRequests);
    };
  }, []);

  useEffect(() => {
    if (!selectedReq) return;

    const refreshSelectedRequest = () => {
      getRequest(selectedReq.id)
        .then((request) => {
          if (detailRequestId.current === selectedReq.id) setSelectedReq(request);
        })
        .catch((error) => console.error('Failed to refresh request status', error));
    };
    const intervalId = window.setInterval(refreshSelectedRequest, 30000);
    window.addEventListener('focus', refreshSelectedRequest);
    return () => {
      window.clearInterval(intervalId);
      window.removeEventListener('focus', refreshSelectedRequest);
    };
  }, [selectedReq?.id]);

  const openRequest = async (request: MaintenanceRequest) => {
    detailRequestId.current = request.id;
    setSelectedReq(request);
    setDetailLoading(true);
    setDetailError(null);
    try {
      const currentRequest = await getRequest(request.id);
      if (detailRequestId.current === request.id) setSelectedReq(currentRequest);
    } catch (error) {
      console.error('Failed to refresh request details', error);
      if (detailRequestId.current === request.id) {
        setDetailError('Could not refresh this request. The status shown may be out of date.');
      }
    } finally {
      if (detailRequestId.current === request.id) setDetailLoading(false);
    }
  };

  useEffect(() => {
    const requestIdParam = searchParams.get('requestId');
    if (loading || !requestIdParam) return;

    const requestId = Number(requestIdParam);
    setSearchParams({}, { replace: true });
    if (!Number.isInteger(requestId) || requestId < 1) {
      addToast('This notification has an invalid request link', 'error');
      return;
    }

    const request = requests.find((item) => item.id === requestId);
    if (request) void openRequest(request);
    else addToast(`Request #${requestId} could not be found`, 'error');
  }, [loading, requests, searchParams, setSearchParams, addToast]);

  const filtered = requests.filter(r => 
    r.description.toLowerCase().includes(search.toLowerCase()) || 
    r.id.toString().includes(search)
  );

  const columns = [
    { header: 'ID', accessor: (r: MaintenanceRequest) => `REQ-${r.id.toString().padStart(4, '0')}` },
    { header: 'Category', accessor: (r: MaintenanceRequest) => <span className="capitalize">{r.category}</span> },
    { header: 'Location', accessor: (r: MaintenanceRequest) => r.location?.name || `Loc ${r.location_id}` },
    { header: 'Priority', accessor: (r: MaintenanceRequest) => <PriorityBadge priority={r.priority} /> },
    { header: 'Status', accessor: (r: MaintenanceRequest) => <StatusBadge status={r.status} /> },
    { header: 'Date', accessor: (r: MaintenanceRequest) => new Date(r.submitted_at).toLocaleDateString() },
  ];

  return (
    <div>
      <PageHeader title="My Requests" description="View and track all your maintenance requests." />
      
      <div className="card p-6">
        <div className="mb-6 max-w-sm">
          <SearchBar value={search} onChange={setSearch} placeholder="Search requests..." />
        </div>
        
        <DataTable 
          columns={columns} 
          data={filtered} 
          loading={loading} 
          onRowClick={(row) => void openRequest(row)}
        />
      </div>

      <Modal
        isOpen={!!selectedReq}
        onClose={() => {
          detailRequestId.current = null;
          setSelectedReq(null);
          setDetailLoading(false);
        }}
        title="Request Details"
        size="md"
      >
        {detailLoading ? (
          <p role="status" className="text-sm text-slate-500">Refreshing request status...</p>
        ) : selectedReq && (
          <div className="space-y-4">
            {detailError && (
              <p role="alert" className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800">
                {detailError}
              </p>
            )}
            <div className="flex justify-between items-start">
              <div>
                <p className="text-sm text-slate-500">Request ID</p>
                <p className="font-semibold text-slate-900">REQ-{selectedReq.id.toString().padStart(4, '0')}</p>
              </div>
              <StatusBadge status={selectedReq.status} />
            </div>
            
            <div className="grid grid-cols-2 gap-4">
              <div>
                <p className="text-sm text-slate-500">Category</p>
                <p className="font-medium capitalize">{selectedReq.category}</p>
              </div>
              <div>
                <p className="text-sm text-slate-500">Priority</p>
                <PriorityBadge priority={selectedReq.priority} />
              </div>
            </div>

            <div>
              <p className="text-sm text-slate-500">Location</p>
              <p className="font-medium">{selectedReq.location?.name || `Location ${selectedReq.location_id}`}</p>
            </div>

            <div>
              <p className="text-sm text-slate-500">Description</p>
              <div className="p-3 bg-slate-50 rounded-lg border border-slate-100 mt-1">
                <p className="text-sm text-slate-700 whitespace-pre-wrap">{selectedReq.description}</p>
              </div>
            </div>

            {selectedReq.photo_attachment && (
              <div>
                <p className="text-sm text-slate-500 mb-1">Attached Photo</p>
                <img src={getUploadUrl(selectedReq.photo_attachment)} alt="Attachment" className="max-h-48 rounded-lg border border-slate-200" />
              </div>
            )}
          </div>
        )}
      </Modal>
    </div>
  );
};

export default RequestHistory;
