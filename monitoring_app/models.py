from django.db import models
from django.contrib.auth.models import User


class Dataset(models.Model):
    user        = models.ForeignKey(User, on_delete=models.CASCADE)
    name        = models.CharField(max_length=255)
    file        = models.FileField(upload_to='datasets/', blank=True, null=True)
    is_preloaded = models.BooleanField(default=False)
    rows        = models.IntegerField(default=1000)
    columns     = models.IntegerField(default=10)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class MLResult(models.Model):
    ALGO_CHOICES = [
        ('lr', 'Logistic Regression'),
        ('dt', 'Decision Tree'),
        ('rf', 'Random Forest'),
        ('svm', 'Support Vector Machine'),
    ]
    user       = models.ForeignKey(User, on_delete=models.CASCADE)
    dataset    = models.ForeignKey(Dataset, on_delete=models.CASCADE)
    algorithm  = models.CharField(max_length=10, choices=ALGO_CHOICES)
    accuracy   = models.FloatField()
    precision  = models.FloatField()
    recall     = models.FloatField()
    f1_score   = models.FloatField()
    cm_json    = models.TextField()   # JSON 2-D list
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-accuracy']

    def __str__(self):
        return f"{self.get_algorithm_display()} – {self.accuracy:.4f}"


class BlockchainRecord(models.Model):
    dataset      = models.OneToOneField(Dataset, on_delete=models.CASCADE)
    block_index  = models.IntegerField()
    block_hash   = models.CharField(max_length=64)
    previous_hash = models.CharField(max_length=64)
    data_hash    = models.CharField(max_length=64)
    merkle_root  = models.CharField(max_length=64, default='')
    nonce        = models.IntegerField(default=0)
    created_at   = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Block #{self.block_index}"


class PredictionLog(models.Model):
    user            = models.ForeignKey(User, on_delete=models.CASCADE)
    temperature_c   = models.FloatField()
    vibration_g     = models.FloatField()
    pressure_kpa    = models.FloatField()
    humidity_percent = models.FloatField()
    structural_stress_mpa = models.FloatField()
    battery_percent = models.FloatField()
    sensor_id       = models.CharField(max_length=20, default='SENSOR_001')
    location        = models.CharField(max_length=50, default='Bridge_A')
    result          = models.CharField(max_length=20)
    confidence      = models.FloatField(null=True, blank=True)
    created_at      = models.DateTimeField(auto_now_add=True)


class EthereumRecord(models.Model):
    """Tracks each IoT data write to the Ethereum smart contract (hello-eth)."""

    STATUS_CHOICES = [
        ('pending',   'Pending'),
        ('confirmed', 'Confirmed'),
        ('failed',    'Failed'),
        ('offline',   'Node Offline'),
    ]

    prediction_log   = models.ForeignKey(
        PredictionLog, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='eth_records'
    )
    # Ethereum transaction details
    tx_hash          = models.CharField(max_length=66, blank=True, default='')
    eth_block_number = models.IntegerField(null=True, blank=True)
    contract_address = models.CharField(max_length=42, blank=True, default='')
    # IPFS pin (optional)
    ipfs_cid         = models.CharField(max_length=100, blank=True, default='')
    # JSON payload sent to the contract
    stored_data_json = models.TextField(blank=True, default='')
    # Status of the on-chain write
    status           = models.CharField(max_length=12, choices=STATUS_CHOICES, default='pending')
    error_message    = models.TextField(blank=True, default='')
    created_at       = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"EthRecord [{self.status}] tx={self.tx_hash[:10] if self.tx_hash else 'none'}…"
