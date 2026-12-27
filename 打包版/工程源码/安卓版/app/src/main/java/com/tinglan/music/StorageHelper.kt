package com.tinglan.music

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.os.ParcelFileDescriptor
import android.provider.DocumentsContract
import android.provider.MediaStore
import android.provider.OpenableColumns
import androidx.documentfile.provider.DocumentFile
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream

object StorageHelper {
    private const val PREFS_NAME = "tinglan_storage_prefs"
    private const val KEY_TREE_URI = "custom_tree_uri"
    private const val DEFAULT_SUBFOLDER = "音乐下载"

    @Volatile
    private var appContext: Context? = null

    fun init(context: Context) {
        appContext = context.applicationContext
    }

    private fun requireCtx(): Context {
        return appContext ?: throw IllegalStateException("StorageHelper not initialized")
    }

    fun getSavedTreeUri(): Uri? {
        val ctx = requireCtx()
        val raw = ctx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getString(KEY_TREE_URI, null) ?: return null
        return try {
            val uri = Uri.parse(raw)
            val doc = DocumentFile.fromTreeUri(ctx, uri)
            if (doc != null && doc.exists() && doc.canWrite()) {
                uri
            } else {
                null
            }
        } catch (_: Throwable) {
            null
        }
    }

    fun formatTreeUriLabel(treeUri: Uri): String {
        val ctx = requireCtx()
        return try {
            val docId = DocumentsContract.getTreeDocumentId(treeUri)
            when {
                docId.startsWith("primary:") -> {
                    val rel = docId.removePrefix("primary:").trim('/')
                    if (rel.isEmpty()) "内部存储根目录" else "内部存储/$rel"
                }
                docId.contains(":") -> {
                    val parts = docId.split(":", limit = 2)
                    val rel = parts.getOrElse(1) { "" }.trim('/')
                    if (rel.isEmpty()) "存储卡" else "存储卡/$rel"
                }
                else -> DocumentFile.fromTreeUri(ctx, treeUri)?.name ?: "自定义文件夹"
            }
        } catch (_: Throwable) {
            DocumentFile.fromTreeUri(ctx, treeUri)?.name ?: "自定义文件夹"
        }
    }

    fun getFolderInfoJson(): String {
        val customUri = getSavedTreeUri()
        val obj = JSONObject()
        if (customUri != null) {
            obj.put("mode", "custom")
            obj.put("label", formatTreeUriLabel(customUri))
            obj.put("uri", customUri.toString())
        } else {
            obj.put("mode", "default")
            obj.put("label", "内部存储/Download/$DEFAULT_SUBFOLDER")
            obj.put("uri", "")
        }
        return obj.toString()
    }

    fun setCustomTreeUri(treeUri: Uri): String {
        val ctx = requireCtx()
        val flags = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
        try {
            ctx.contentResolver.takePersistableUriPermission(treeUri, flags)
        } catch (_: Throwable) {
        }
        ctx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_TREE_URI, treeUri.toString())
            .apply()
        return getFolderInfoJson()
    }

    fun resetToDefaultFolder(): String {
        val ctx = requireCtx()
        ctx.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .remove(KEY_TREE_URI)
            .apply()
        return getFolderInfoJson()
    }

    private fun sanitizePart(input: String, maxLen: Int = 80): String {
        val cleaned = input.replace(Regex("""[\\/:*?"<>|\r\n\t]+"""), "_")
            .trim(' ', '.')
        return (if (cleaned.isEmpty()) "未知曲目" else cleaned).take(maxLen)
    }

    fun saveAudioFile(stagingPath: String, baseName: String, ext: String, mimeType: String): String {
        val ctx = requireCtx()
        val srcFile = File(stagingPath)
        if (!srcFile.isFile || srcFile.length() <= 0L) {
            return JSONObject().put("ok", false).put("error", "临时音频文件为空").toString()
        }

        val cleanBase = sanitizePart(baseName, 110)
        val cleanExt = ext.lowercase().trim('.', ' ').ifEmpty { "mp3" }
        val customUri = getSavedTreeUri()

        return try {
            if (customUri != null) {
                saveToCustomTree(ctx, srcFile, customUri, cleanBase, cleanExt, mimeType)
            } else {
                saveToDefaultDownloads(ctx, srcFile, cleanBase, cleanExt, mimeType)
            }
        } catch (err: Throwable) {
            JSONObject()
                .put("ok", false)
                .put("error", err.message ?: "写入目标文件夹失败")
                .toString()
        }
    }

    private fun saveToCustomTree(
        ctx: Context,
        srcFile: File,
        treeUri: Uri,
        cleanBase: String,
        cleanExt: String,
        mimeType: String
    ): String {
        val dir = DocumentFile.fromTreeUri(ctx, treeUri)
            ?: throw IllegalStateException("所选文件夹不可访问，请重新选择")
        if (!dir.canWrite()) {
            throw IllegalStateException("所选文件夹无写入权限，请重新选择")
        }

        var candidate = "$cleanBase.$cleanExt"
        var index = 1
        while (dir.findFile(candidate) != null && index < 200) {
            candidate = "$cleanBase ($index).$cleanExt"
            index++
        }

        val targetDoc = dir.createFile(mimeType, candidate)
            ?: dir.createFile("application/octet-stream", candidate)
            ?: throw IllegalStateException("无法在所选目录创建音频文件")

        // Ensure OEM storage providers did not append a duplicate/mismatched extension
        val actualBefore = targetDoc.name
        if (actualBefore != null && actualBefore != candidate && dir.findFile(candidate) == null) {
            try {
                targetDoc.renameTo(candidate)
            } catch (_: Throwable) {
            }
        }

        ctx.contentResolver.openOutputStream(targetDoc.uri, "w")?.use { out ->
            FileInputStream(srcFile).use { input ->
                input.copyTo(out, 128 * 1024)
                out.flush()
            }
        } ?: throw IllegalStateException("无法打开输出文件流")

        val finalName = targetDoc.name ?: candidate
        val folderLabel = formatTreeUriLabel(treeUri)
        return JSONObject()
            .put("ok", true)
            .put("uri", targetDoc.uri.toString())
            .put("filename", finalName)
            .put("folder", folderLabel)
            .toString()
    }

    private fun saveToDefaultDownloads(
        ctx: Context,
        srcFile: File,
        cleanBase: String,
        cleanExt: String,
        mimeType: String
    ): String {
        val desiredName = "$cleanBase.$cleanExt"
        val folderLabel = "内部存储/Download/$DEFAULT_SUBFOLDER"

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            val resolver = ctx.contentResolver
            val values = ContentValues().apply {
                put(MediaStore.MediaColumns.DISPLAY_NAME, desiredName)
                put(MediaStore.MediaColumns.MIME_TYPE, mimeType)
                put(
                    MediaStore.MediaColumns.RELATIVE_PATH,
                    "${Environment.DIRECTORY_DOWNLOADS}/$DEFAULT_SUBFOLDER"
                )
                put(MediaStore.MediaColumns.IS_PENDING, 1)
            }
            val itemUri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
                ?: throw IllegalStateException("无法在系统下载目录创建文件")
            try {
                resolver.openOutputStream(itemUri, "w")?.use { out ->
                    FileInputStream(srcFile).use { input ->
                        input.copyTo(out, 128 * 1024)
                        out.flush()
                    }
                } ?: throw IllegalStateException("无法写入系统下载目录")

                val doneValues = ContentValues().apply {
                    put(MediaStore.MediaColumns.IS_PENDING, 0)
                }
                resolver.update(itemUri, doneValues, null, null)
            } catch (e: Throwable) {
                try {
                    resolver.delete(itemUri, null, null)
                } catch (_: Throwable) {
                }
                throw e
            }

            var actualName = desiredName
            try {
                resolver.query(
                    itemUri,
                    arrayOf(OpenableColumns.DISPLAY_NAME),
                    null,
                    null,
                    null
                )?.use { cursor ->
                    if (cursor.moveToFirst()) {
                        val name = cursor.getString(0)
                        if (!name.isNullOrBlank()) actualName = name
                    }
                }
            } catch (_: Throwable) {
            }

            return JSONObject()
                .put("ok", true)
                .put("uri", itemUri.toString())
                .put("filename", actualName)
                .put("folder", folderLabel)
                .toString()
        } else {
            val publicDl = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS)
            var baseDir = File(publicDl, DEFAULT_SUBFOLDER)
            if (!baseDir.exists() && !baseDir.mkdirs()) {
                val appDl = ctx.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS) ?: ctx.filesDir
                baseDir = File(appDl, DEFAULT_SUBFOLDER)
                baseDir.mkdirs()
            }
            var dest = File(baseDir, desiredName)
            var idx = 1
            while (dest.exists() && idx < 200) {
                dest = File(baseDir, "$cleanBase ($idx).$cleanExt")
                idx++
            }
            FileInputStream(srcFile).use { input ->
                FileOutputStream(dest).use { out ->
                    input.copyTo(out, 128 * 1024)
                    out.flush()
                }
            }
            try {
                MediaScannerConnection.scanFile(
                    ctx,
                    arrayOf(dest.absolutePath),
                    arrayOf(mimeType),
                    null
                )
            } catch (_: Throwable) {
            }
            return JSONObject()
                .put("ok", true)
                .put("uri", Uri.fromFile(dest).toString())
                .put("path", dest.absolutePath)
                .put("filename", dest.name)
                .put("folder", dest.parentFile?.absolutePath ?: folderLabel)
                .toString()
        }
    }

    fun uriExists(uriOrPath: String?): Boolean {
        if (uriOrPath.isNullOrBlank()) return false
        val ctx = requireCtx()
        return try {
            when {
                uriOrPath.startsWith("content://") -> {
                    val uri = Uri.parse(uriOrPath)
                    ctx.contentResolver.query(
                        uri,
                        arrayOf(OpenableColumns.SIZE),
                        null,
                        null,
                        null
                    )?.use { c ->
                        c.moveToFirst() && c.getLong(0) > 0L
                    } ?: false
                }
                uriOrPath.startsWith("file://") -> {
                    val f = File(Uri.parse(uriOrPath).path ?: return false)
                    f.isFile && f.length() > 0L
                }
                else -> {
                    val f = File(uriOrPath)
                    f.isFile && f.length() > 0L
                }
            }
        } catch (_: Throwable) {
            false
        }
    }

    fun openReadFd(uriOrPath: String?): Int {
        if (uriOrPath.isNullOrBlank()) return -1
        val ctx = requireCtx()
        return try {
            val pfd: ParcelFileDescriptor? = when {
                uriOrPath.startsWith("content://") ->
                    ctx.contentResolver.openFileDescriptor(Uri.parse(uriOrPath), "r")
                uriOrPath.startsWith("file://") -> {
                    val f = File(Uri.parse(uriOrPath).path ?: return -1)
                    ParcelFileDescriptor.open(f, ParcelFileDescriptor.MODE_READ_ONLY)
                }
                else -> ParcelFileDescriptor.open(File(uriOrPath), ParcelFileDescriptor.MODE_READ_ONLY)
            }
            pfd?.detachFd() ?: -1
        } catch (_: Throwable) {
            -1
        }
    }
}
