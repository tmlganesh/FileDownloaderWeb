// TorrentToZip Frontend JavaScript

class TorrentToZipApp {
    constructor() {
        this.activeJobs = new Map();
        this.completedJobs = new Map();
        this.updateInterval = null;
        this.init();
    }

    init() {
        this.setupEventListeners();
        this.setupFileInput();
        this.startPolling();
        this.loadExistingJobs();
    }

    setupEventListeners() {
        // Upload form submission
        const uploadForm = document.getElementById('uploadForm');
        uploadForm.addEventListener('submit', (e) => this.handleUpload(e));

        // File input change
        const fileInput = document.getElementById('torrentFile');
        fileInput.addEventListener('change', (e) => this.handleFileSelect(e));

        // Modal close
        window.addEventListener('click', (e) => {
            const modal = document.getElementById('jobModal');
            if (e.target === modal) {
                this.closeModal();
            }
        });

        // Drag and drop
        const fileLabel = document.querySelector('.file-input-label');
        fileLabel.addEventListener('dragover', (e) => this.handleDragOver(e));
        fileLabel.addEventListener('drop', (e) => this.handleDrop(e));
    }

    setupFileInput() {
        const fileInput = document.getElementById('torrentFile');
        const fileLabel = document.querySelector('.file-input-label');

        fileInput.addEventListener('change', () => {
            if (fileInput.files.length > 0) {
                fileLabel.classList.add('has-file');
                fileLabel.querySelector('span').textContent = fileInput.files[0].name;
            } else {
                fileLabel.classList.remove('has-file');
                fileLabel.querySelector('span').textContent = 'Choose .torrent file or drag & drop here';
            }
        });
    }

    handleDragOver(e) {
        e.preventDefault();
        e.stopPropagation();
        e.dataTransfer.dropEffect = 'copy';
    }

    handleDrop(e) {
        e.preventDefault();
        e.stopPropagation();

        const files = e.dataTransfer.files;
        if (files.length > 0 && files[0].name.endsWith('.torrent')) {
            document.getElementById('torrentFile').files = files;
            this.handleFileSelect({ target: { files: files } });
        } else {
            this.showStatus('Please drop a valid .torrent file', 'error');
        }
    }

    handleFileSelect(e) {
        const file = e.target.files[0];
        if (file) {
            if (!file.name.endsWith('.torrent')) {
                this.showStatus('Please select a valid .torrent file', 'error');
                e.target.value = '';
                return;
            }

            if (file.size > 100 * 1024 * 1024) { // 100MB
                this.showStatus('File too large. Maximum size is 100MB', 'error');
                e.target.value = '';
                return;
            }

            this.showStatus(`Selected: ${file.name}`, 'info');
        }
    }

    async handleUpload(e) {
        e.preventDefault();

        const formData = new FormData();
        const fileInput = document.getElementById('torrentFile');
        const fastMode = document.getElementById('fastMode').checked;

        if (!fileInput.files.length) {
            this.showStatus('Please select a torrent file', 'error');
            return;
        }

        formData.append('torrent_file', fileInput.files[0]);
        formData.append('fast_mode', fastMode);

        const uploadBtn = document.getElementById('uploadBtn');
        uploadBtn.disabled = true;
        uploadBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Uploading...';

        try {
            const response = await fetch('/upload', {
                method: 'POST',
                body: formData
            });

            const result = await response.json();

            if (result.success) {
                this.showStatus(`Upload successful! Job ID: ${result.job_id}`, 'success');
                
                // Reset form
                document.getElementById('uploadForm').reset();
                document.querySelector('.file-input-label').classList.remove('has-file');
                document.querySelector('.file-input-label span').textContent = 'Choose .torrent file or drag & drop here';
                
                // Add job to tracking
                this.addJobToTracking(result.job_id);
            } else {
                this.showStatus(`Upload failed: ${result.error}`, 'error');
            }
        } catch (error) {
            this.showStatus(`Upload failed: ${error.message}`, 'error');
        } finally {
            uploadBtn.disabled = false;
            uploadBtn.innerHTML = '<i class="fas fa-rocket"></i> Start Conversion';
        }
    }

    showStatus(message, type) {
        const statusDiv = document.getElementById('uploadStatus');
        statusDiv.className = `status-message status-${type}`;
        statusDiv.textContent = message;
        statusDiv.style.display = 'block';

        // Auto-hide after 5 seconds
        setTimeout(() => {
            statusDiv.style.display = 'none';
        }, 5000);
    }

    async loadExistingJobs() {
        try {
            const response = await fetch('/jobs');
            const jobs = await response.json();

            for (const [jobId, job] of Object.entries(jobs)) {
                if (job.is_active) {
                    this.activeJobs.set(jobId, job);
                } else {
                    this.completedJobs.set(jobId, job);
                }
            }

            this.updateJobsDisplay();
        } catch (error) {
            console.error('Failed to load existing jobs:', error);
        }
    }

    addJobToTracking(jobId) {
        // Add to active jobs and start polling for this specific job
        this.pollJobStatus(jobId);
    }

    async pollJobStatus(jobId) {
        try {
            const response = await fetch(`/status/${jobId}`);
            const job = await response.json();

            if (job.error) {
                console.error(`Job ${jobId} not found:`, job.error);
                return;
            }

            // Update job in appropriate collection
            if (job.is_active && ['queued', 'parsing', 'downloading', 'zipping'].includes(job.status)) {
                this.activeJobs.set(jobId, job);
                this.completedJobs.delete(jobId);
            } else {
                this.completedJobs.set(jobId, job);
                this.activeJobs.delete(jobId);
            }

            this.updateJobsDisplay();

            // Continue polling if job is still active
            if (job.is_active && !['completed', 'failed', 'cancelled'].includes(job.status)) {
                setTimeout(() => this.pollJobStatus(jobId), 2000);
            }
        } catch (error) {
            console.error(`Failed to poll job ${jobId}:`, error);
        }
    }

    startPolling() {
        // Poll all active jobs every 3 seconds
        this.updateInterval = setInterval(() => {
            this.activeJobs.forEach((_, jobId) => {
                this.pollJobStatus(jobId);
            });
        }, 3000);
    }

    updateJobsDisplay() {
        this.updateActiveJobsDisplay();
        this.updateCompletedJobsDisplay();
    }

    updateActiveJobsDisplay() {
        const container = document.getElementById('activeJobs');
        
        if (this.activeJobs.size === 0) {
            container.innerHTML = '<p class="no-jobs">No active jobs</p>';
            return;
        }

        const jobsHTML = Array.from(this.activeJobs.entries())
            .map(([jobId, job]) => this.createJobCard(jobId, job, true))
            .join('');

        container.innerHTML = jobsHTML;
    }

    updateCompletedJobsDisplay() {
        const container = document.getElementById('completedJobs');
        
        if (this.completedJobs.size === 0) {
            container.innerHTML = '<p class="no-jobs">No completed jobs</p>';
            return;
        }

        // Show only last 10 completed jobs
        const recentJobs = Array.from(this.completedJobs.entries())
            .sort(([, a], [, b]) => (b.completion_time || 0) - (a.completion_time || 0))
            .slice(0, 10);

        const jobsHTML = recentJobs
            .map(([jobId, job]) => this.createJobCard(jobId, job, false))
            .join('');

        container.innerHTML = jobsHTML;
    }

    createJobCard(jobId, job, isActive) {
        const statusClass = `status-${job.status}`;
        const createdTime = new Date(job.created_time * 1000).toLocaleString();
        
        // Progress information
        let progressHTML = '';
        if (job.progress && Object.keys(job.progress).length > 0) {
            const progress = job.progress;
            const progressPercent = progress.progress || 0;
            
            progressHTML = `
                <div class="progress-container">
                    <div class="progress-bar">
                        <div class="progress-fill" style="width: ${progressPercent}%"></div>
                    </div>
                    <div class="progress-text">
                        <span>${progressPercent.toFixed(1)}% - ${job.stage || job.status}</span>
                        <span>${this.formatSpeed(progress.download_rate || 0)}</span>
                    </div>
                </div>
            `;

            // Show detailed download information
            if (progress.downloaded_bytes !== undefined || progress.total_bytes !== undefined) {
                const downloaded = this.formatSize(progress.downloaded_bytes || 0);
                const total = this.formatSize(progress.total_bytes || progress.total_size || 0);
                const eta = this.formatTime(progress.eta || 0);
                
                progressHTML += `
                    <div class="download-info">
                        <div class="info-item">
                            <span class="info-value">${downloaded} / ${total}</span>
                            <span class="info-label">Downloaded</span>
                        </div>
                        <div class="info-item">
                            <span class="info-value">${this.formatSpeed(progress.download_rate || 0)}</span>
                            <span class="info-label">Current Speed</span>
                        </div>
                        ${progress.peak_speed ? `
                            <div class="info-item">
                                <span class="info-value">${this.formatSpeed(progress.peak_speed)}</span>
                                <span class="info-label">Peak Speed</span>
                            </div>
                        ` : ''}
                        ${progress.average_speed ? `
                            <div class="info-item">
                                <span class="info-value">${this.formatSpeed(progress.average_speed)}</span>
                                <span class="info-label">Avg Speed</span>
                            </div>
                        ` : ''}
                        <div class="info-item">
                            <span class="info-value">${eta}</span>
                            <span class="info-label">ETA</span>
                        </div>
                        ${progress.current_file ? `
                            <div class="info-item">
                                <span class="info-value" style="font-size: 0.9rem;">${progress.current_file}</span>
                                <span class="info-label">Current File</span>
                            </div>
                        ` : ''}
                    </div>
                `;
                
                // Show file progress if available
                if (progress.files_completed !== undefined && progress.total_files !== undefined) {
                    progressHTML += `
                        <div class="file-progress">
                            <small>Files: ${progress.files_completed}/${progress.total_files} completed</small>
                            ${progress.file_progress !== undefined ? `
                                <div class="progress-bar" style="height: 4px; margin-top: 4px;">
                                    <div class="progress-fill" style="width: ${progress.file_progress}%; background: #48bb78;"></div>
                                </div>
                            ` : ''}
                        </div>
                    `;
                }
            }
        }

        // ZIP progress
        if (job.zip_progress && Object.keys(job.zip_progress).length > 0) {
            const zipProgress = job.zip_progress;
            const zipPercent = zipProgress.progress || 0;
            
            progressHTML += `
                <div class="progress-container">
                    <h4>ZIP Creation Progress</h4>
                    <div class="progress-bar">
                        <div class="progress-fill" style="width: ${zipPercent}%"></div>
                    </div>
                    <div class="progress-text">
                        <span>${zipPercent.toFixed(1)}% - ${zipProgress.processed_files}/${zipProgress.total_files} files</span>
                        <span>${zipProgress.speed_formatted || ''}</span>
                    </div>
                </div>
            `;
        }

        // Torrent info
        let torrentInfoHTML = '';
        if (job.torrent_info) {
            torrentInfoHTML = `
                <div class="download-info">
                    <div class="info-item">
                        <span class="info-value">${job.torrent_info.file_count}</span>
                        <span class="info-label">Files</span>
                    </div>
                    <div class="info-item">
                        <span class="info-value">${job.torrent_info.total_size}</span>
                        <span class="info-label">Total Size</span>
                    </div>
                    <div class="info-item">
                        <span class="info-value">${job.fast_mode ? 'Yes' : 'No'}</span>
                        <span class="info-label">Fast Mode</span>
                    </div>
                </div>
            `;
        }

        // Action buttons
        let actionsHTML = '';
        if (isActive && ['queued', 'parsing', 'downloading', 'zipping'].includes(job.status)) {
            actionsHTML = `
                <button class="btn-danger" onclick="app.cancelJob('${jobId}')">
                    <i class="fas fa-stop"></i> Cancel
                </button>
            `;
        } else if (job.status === 'completed' && job.zip_path) {
            actionsHTML = `
                <a href="/download/${jobId}" class="btn-success">
                    <i class="fas fa-download"></i> Download ZIP
                </a>
            `;
        }

        actionsHTML += `
            <button class="btn-secondary" onclick="app.showJobDetails('${jobId}')">
                <i class="fas fa-info-circle"></i> Details
            </button>
        `;

        return `
            <div class="job-card">
                <div class="job-header">
                    <div class="job-info">
                        <div class="job-title">${job.torrent_info?.name || job.filename || 'Unknown Torrent'}</div>
                        <div class="job-meta">Created: ${createdTime} | ID: ${jobId.substring(0, 8)}</div>
                    </div>
                    <div class="job-actions">
                        ${actionsHTML}
                    </div>
                </div>
                
                <div class="job-status">
                    <span class="status-badge ${statusClass}">${job.status}</span>
                    ${job.error ? `<p style="color: #e53e3e; margin-top: 10px;"><i class="fas fa-exclamation-triangle"></i> ${job.error}</p>` : ''}
                </div>

                ${torrentInfoHTML}
                ${progressHTML}
            </div>
        `;
    }

    async cancelJob(jobId) {
        if (!confirm('Are you sure you want to cancel this job? All progress will be lost.')) {
            return;
        }

        // Disable the cancel button to prevent multiple clicks
        const cancelButton = document.querySelector(`button[onclick="app.cancelJob('${jobId}')"]`);
        if (cancelButton) {
            cancelButton.disabled = true;
            cancelButton.innerHTML = '<i class="fas fa-spinner fa-spin"></i> Cancelling...';
        }

        try {
            const response = await fetch(`/cancel/${jobId}`, { method: 'POST' });
            const result = await response.json();

            if (result.success) {
                this.showStatus('Job cancelled successfully', 'info');
                // Update job status immediately
                this.pollJobStatus(jobId);
            } else {
                this.showStatus(`Failed to cancel job: ${result.error}`, 'error');
                // Re-enable button on failure
                if (cancelButton) {
                    cancelButton.disabled = false;
                    cancelButton.innerHTML = '<i class="fas fa-stop"></i> Cancel';
                }
            }
        } catch (error) {
            this.showStatus(`Failed to cancel job: ${error.message}`, 'error');
            // Re-enable button on error
            if (cancelButton) {
                cancelButton.disabled = false;
                cancelButton.innerHTML = '<i class="fas fa-stop"></i> Cancel';
            }
        }
    }

    showJobDetails(jobId) {
        const job = this.activeJobs.get(jobId) || this.completedJobs.get(jobId);
        if (!job) return;

        const modal = document.getElementById('jobModal');
        const title = document.getElementById('modalTitle');
        const content = document.getElementById('modalContent');

        title.textContent = `Job Details: ${job.torrent_info?.name || job.filename || 'Unknown'}`;
        
        const details = `
            <div class="job-details">
                <h4>Basic Information</h4>
                <p><strong>Job ID:</strong> ${jobId}</p>
                <p><strong>Status:</strong> <span class="status-badge status-${job.status}">${job.status}</span></p>
                <p><strong>Created:</strong> ${new Date(job.created_time * 1000).toLocaleString()}</p>
                <p><strong>Fast Mode:</strong> ${job.fast_mode ? 'Yes' : 'No'}</p>
                ${job.error ? `<p><strong>Error:</strong> <span style="color: #e53e3e;">${job.error}</span></p>` : ''}
                
                ${job.torrent_info ? `
                    <h4>Torrent Information</h4>
                    <p><strong>Name:</strong> ${job.torrent_info.name}</p>
                    <p><strong>Total Size:</strong> ${job.torrent_info.total_size}</p>
                    <p><strong>File Count:</strong> ${job.torrent_info.file_count}</p>
                    <p><strong>Info Hash:</strong> <code style="font-family: monospace; background: #f1f5f9; padding: 2px 4px;">${job.torrent_info.info_hash}</code></p>
                ` : ''}

                ${job.progress && Object.keys(job.progress).length > 0 ? `
                    <h4>Download Progress</h4>
                    <p><strong>Progress:</strong> ${(job.progress.progress || 0).toFixed(1)}%</p>
                    <p><strong>Download Rate:</strong> ${this.formatSpeed(job.progress.download_rate || 0)}</p>
                    <p><strong>Downloaded:</strong> ${this.formatSize(job.progress.downloaded_bytes || job.progress.downloaded || 0)} / ${this.formatSize(job.progress.total_bytes || job.progress.total_size || 0)}</p>
                    <p><strong>ETA:</strong> ${this.formatTime(job.progress.eta || 0)}</p>
                    ${job.progress.current_file ? `<p><strong>Current File:</strong> ${job.progress.current_file}</p>` : ''}
                    ${job.progress.files_completed !== undefined ? `<p><strong>Files Completed:</strong> ${job.progress.files_completed}/${job.progress.total_files}</p>` : ''}
                    <p><strong>Status:</strong> ${job.progress.status || 'Unknown'}</p>
                ` : ''}

                ${job.zip_progress && Object.keys(job.zip_progress).length > 0 ? `
                    <h4>ZIP Creation Progress</h4>
                    <p><strong>Progress:</strong> ${(job.zip_progress.progress || 0).toFixed(1)}%</p>
                    <p><strong>Files Processed:</strong> ${job.zip_progress.processed_files || 0} / ${job.zip_progress.total_files || 0}</p>
                    <p><strong>Size Processed:</strong> ${job.zip_progress.processed_size_formatted || 'N/A'} / ${job.zip_progress.total_size_formatted || 'N/A'}</p>
                    <p><strong>Speed:</strong> ${job.zip_progress.speed_formatted || 'N/A'}</p>
                ` : ''}
            </div>
        `;

        content.innerHTML = details;
        modal.style.display = 'block';
    }

    closeModal() {
        document.getElementById('jobModal').style.display = 'none';
    }

    // Utility functions
    formatSize(bytes) {
        if (!bytes || bytes === 0) return '0 B';
        
        const units = ['B', 'KB', 'MB', 'GB', 'TB'];
        let size = bytes;
        let unitIndex = 0;
        
        while (size >= 1024 && unitIndex < units.length - 1) {
            size /= 1024;
            unitIndex++;
        }
        
        return `${size.toFixed(2)} ${units[unitIndex]}`;
    }

    formatSpeed(bytesPerSecond) {
        return `${this.formatSize(bytesPerSecond)}/s`;
    }

    formatTime(seconds) {
        if (!seconds || seconds <= 0) return 'Unknown';
        
        const hours = Math.floor(seconds / 3600);
        const minutes = Math.floor((seconds % 3600) / 60);
        const secs = Math.floor(seconds % 60);
        
        if (hours > 0) {
            return `${hours}h ${minutes}m ${secs}s`;
        } else if (minutes > 0) {
            return `${minutes}m ${secs}s`;
        } else {
            return `${secs}s`;
        }
    }
}

// Global functions for onclick handlers
function closeModal() {
    app.closeModal();
}

// Initialize app when page loads
let app;
document.addEventListener('DOMContentLoaded', () => {
    app = new TorrentToZipApp();
});

// Export for use in HTML onclick handlers
window.app = app;