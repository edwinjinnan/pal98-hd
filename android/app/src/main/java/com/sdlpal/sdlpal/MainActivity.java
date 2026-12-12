/* -*- mode: c; tab-width: 4; c-basic-offset: 4; c-file-style: "linux" -*- */
//
// Copyright (c) 2009-2011, Wei Mingzhi <whistler_wmz@users.sf.net>.
// Copyright (c) 2011-2026, SDLPAL development team.
// All rights reserved.
//
// This file is part of SDLPAL.
//
// SDLPAL is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3
// as published by the Free Software Foundation.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
//
// You should have received a copy of the GNU General Public License
// along with this program.  If not, see <http://www.gnu.org/licenses/>.
//

package com.sdlpal.sdlpal;

import android.Manifest;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.Context;
import android.content.pm.PackageManager;
import android.os.*;
import androidx.annotation.NonNull;
import android.app.Activity;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import androidx.appcompat.app.AlertDialog;
import androidx.appcompat.app.AppCompatActivity;
import android.provider.Settings;
import android.net.Uri;
import android.util.Log;
import android.provider.DocumentsContract;
import android.content.ContentResolver;
import androidx.documentfile.provider.DocumentFile;
import androidx.activity.result.*;
import androidx.activity.result.contract.*;

import java.io.*;

public class MainActivity extends AppCompatActivity {

    static {
        System.loadLibrary("SDL3");
        System.loadLibrary("main");
    }

    private static MainActivity mSingleton;
    // For the file functions, which the game calls while no MainActivity exists.
    private static Context mAppContext;
    private ActivityResultLauncher<Intent> permissionRequestLauncher;

    private static final String TAG = "sdlpal-debug";

    private static Uri docTreeUri = null;
    private static String docUri = null;
    private static String basePath = "";
    private static String dataPath = "";
    private static String cachePath = "";

    public static String getBasePath() {
        return basePath;
    }

    private static void setBasePath(String basepath) {
        SetAppPath(basepath, dataPath, cachePath);
    }

    public static native void setAppPath(String basepath, String datapath, String cachepath);
    public static void SetAppPath(String basepath, String datapath, String cachepath)
    {
        basePath = basepath;
        dataPath = datapath;
        cachePath = cachepath;
        setAppPath(basePath, dataPath, cachePath);
    }

    public static boolean crashed = false;
    public static boolean blocked = false;

    private final AppCompatActivity mActivity = this;

    interface RequestForPermissions {
        void request();
    }

    private void alertUser(int id, final RequestForPermissions req) {
        AlertDialog.Builder builder = new AlertDialog.Builder(this);
        builder.setMessage(id);
        builder.setCancelable(false);
        builder.setPositiveButton(android.R.string.ok, new DialogInterface.OnClickListener() {
            @Override
            public void onClick(DialogInterface dialogInterface, int i) {
                req.request();
            }
        });
        builder.setNegativeButton(android.R.string.cancel, new DialogInterface.OnClickListener() {
            @Override
            public void onClick(DialogInterface dialogInterface, int i) {
                System.exit(1);
            }
        });
        builder.create().show();
    }

    private static int getFileDescriptorFromUri(Uri data, String mode) {
        try {
            ContentResolver cr = mAppContext.getContentResolver();
            ParcelFileDescriptor inputPFD = cr.openFileDescriptor(data, mode);
            if (inputPFD == null) {
                Log.e(TAG, "getFileDescriptorFromUri: Failed to get parcel file descriptor ");
                return -1;
            }
            return inputPFD.detachFd();
        } catch (Exception e) {
            Log.w(TAG, "getFileDescriptorFromUri:" + e.toString());
        }
        return -1;
    }

    public static Uri getDocumentUriFromPath(String path) {
        try {
            if(basePath.isEmpty())
                throw new Exception("basePath is empty");
            path = path.replace(basePath, "");
            path = path.replace("/","%2F");
            String pathUri = docUri + "%2F" + path;
            pathUri = pathUri.replace("%2F%2F","%2F");
            String documentId = DocumentsContract.getDocumentId(Uri.parse(pathUri));
            Uri documentUri = DocumentsContract.buildDocumentUriUsingTree(docTreeUri, documentId);
            return documentUri;
        } catch (Exception e) {
            Log.w(TAG, "Exception: getDocumentUriFromPath:" + e.toString());
        }
        return null;
    }

    public static boolean isExternalStorageDocument(Uri uri) {
        return "com.android.externalstorage.documents".equals(uri.getAuthority());
    }

    public static String getPath(final Uri uri) {
        Context context = mAppContext;
        // DocumentProvider
        if (DocumentsContract.isTreeUri(uri)) {
            if (isExternalStorageDocument(uri)) {
                final String docId = DocumentsContract.getTreeDocumentId(uri);
                final String[] split = docId.split(":");
                final String type = split[0];
                if ("primary".equalsIgnoreCase(type)) {
                    return Environment.getExternalStorageDirectory() + "/" + split[1];
                }else{
                    return Environment.getExternalStorageDirectory().getPath().replace("emulated/0",type) + "/" + split[1];
                }
            }
        }else
        if (DocumentsContract.isDocumentUri(context, uri)) {
            // ExternalStorageProvider
            if (isExternalStorageDocument(uri)) {
                final String docId = DocumentsContract.getDocumentId(uri);
                final String[] split = docId.split(":");
                final String type = split[0];

                if ("primary".equalsIgnoreCase(type)) {
                    return Environment.getExternalStorageDirectory() + "/" + split[1];
                }else{
                    return Environment.getExternalStorageDirectory().getPath().replace("emulated/0",type) + "/" + split[1];
                }
            }
        }

        return "";
    }

    public static int SAF_access(String path, int mode) {
        if( path.startsWith("/data/") ) {
            File file = new File(path);
            return file.exists() ? 0 : -1;
        }
        return getFileDescriptorFromUri(getDocumentUriFromPath(path), "r") != -1 ? 0 : -1;
    }

    public static int SAF_fopen(String path, String mode) {
        Context context = mAppContext;
        Uri uri = getDocumentUriFromPath(path);
        mode = mode.substring(0,1);
        try {
            File file = new File(path);
            DocumentFile documentFile = DocumentFile.fromSingleUri(context, uri);
            if( mode.equals("w") && documentFile != null && !documentFile.exists() ) {
                if( path.startsWith("/data") ) {
                    file.createNewFile();
                    file.setReadable(true);
                    file.setWritable(true);
                }else if( path.startsWith("/storage") ) {
                    DocumentFile baseDocument = DocumentFile.fromTreeUri(context, docTreeUri);
                    if (documentFile != null) {
                        DocumentFile newFile = baseDocument.createFile("application/octet-stream", file.getName());
                        if (newFile != null) {
                            uri = newFile.getUri();
                        } 
                    }
                }
            }
            if(path.startsWith("/data"))
                uri = Uri.fromFile( file );
        }catch (Exception e) {
            Log.w(TAG, "Exception: SAF_fopen create file for writing:" + e.toString());
        }
        return getFileDescriptorFromUri(uri, mode);
    }

    protected static void setPersistedUri(Uri uri, boolean save) {
        try{
            if (uri != null) {
                docTreeUri = uri;
                docUri = uri.toString().replace("tree", "document");
                String filePath = getPath(uri);
                setBasePath(filePath);
                if(save)
                    savePersistedUriToCache();
            }
        }catch(Exception e) {
            Log.v(TAG,"setPersistedUri exception:" + e.toString());
        }
    }
    public static void setPersistedUri(Uri uri) {
        setPersistedUri(uri, true);
    }

    public static Uri getDocTreeUri() {
        return docTreeUri;
    }

    private static void readPersistedUriFromCache() throws IOException {
        File persistFile = new File(cachePath + "/persisted");
        int length = (int) persistFile.length();
        byte[] bytes = new byte[length];
        FileInputStream in = new FileInputStream(persistFile);
        in.read(bytes);
        String contents = new String(bytes);
        Uri uri = Uri.parse(contents);
        setPersistedUri(uri, false);
        in.close();
        basePath = getPath(uri);
    }

    protected void loadPersistedUriFromCache() {
        try {
            readPersistedUriFromCache();
        }catch(FileNotFoundException e) {
            blocked = true;
            alertUser(R.string.toast_requestpermission, new RequestForPermissions() {
                                                            @Override
                                                            public void request() {
                                                                Intent i = new Intent(Intent.ACTION_OPEN_DOCUMENT_TREE);
                                                                i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION);
                                                                mSingleton.permissionRequestLauncher.launch(i);
                                                            }
                                                        });
        }catch(Exception e) {
            Log.w(TAG, "Exception: loadPersistedUriFromCache:"+e.toString());
        }
    }

    protected static void savePersistedUriToCache() {
        if (docTreeUri != null) {
            File persistFile = new File(cachePath + "/persisted");
            FileOutputStream out;
            try {
                out = new FileOutputStream(persistFile);
                out.write(docTreeUri.toString().getBytes());
                out.close();
            } catch(Exception e) {
                Log.w(TAG, "Exception: savePersistedUriToCache:"+e.toString());
            }
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        mSingleton = this;
        mAppContext = getApplicationContext();
        String root = getIntent().getStringExtra("root");
        if (root != null)
            getSharedPreferences("pal98hd", 0).edit().putString("root", root).apply();
        // 调试：--es env "SDLPAL_AUTO_BATTLE=45000:13:12;..." 设环境变量（引擎的自动测试开关，同 Mac 版 tools/run.sh）
        String env = getIntent().getStringExtra("env");
        if (env != null) {
            for (String kv : env.split(";")) {
                int i = kv.indexOf('=');
                try {
                    if (i > 0) android.system.Os.setenv(kv.substring(0, i), kv.substring(i + 1), true);
                } catch (Exception e) {
                    Log.w(TAG, "setenv " + kv + ": " + e);
                }
            }
        }
        permissionRequestLauncher = registerForActivityResult(
        new ActivityResultContracts.StartActivityForResult(),
        new ActivityResultCallback<ActivityResult>() {
            @Override
            public void onActivityResult(ActivityResult result) {
                if (result.getResultCode() == Activity.RESULT_OK) {
                    Intent data = result.getData();
                    Uri uri = data.getData();
                    getContentResolver().takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
                    setPersistedUri(uri);
                    StartGame();
                }
            }
        });
    }

    public void onStart() {
        super.onStart();
        cachePath = mAppContext.getCacheDir().getPath();
        setAppPaths();
        // 高清重制：没有资源就先导入资源包（.pal98pak）；资源包里的地图 AVIF、过场 mp4 首次启动转成 JPEG，转好才进游戏
        String root = resourceRoot(mAppContext);
        if (InstallActivity.needsImport(root) || InstallActivity.needsInstall(root)) {
            Intent intent = new Intent(this, InstallActivity.class);
            intent.setFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP);
            startActivity(intent);
            finish();
            return;
        }
        StartGame();
    }

    public static native void setHDArtPath(String path);

    // 高清重制：资源根目录，下面是 game/（原版游戏文件）和 hd2d_pack/（美术包）。
    // 默认 App 私有外部目录（adb push 进去）；以后资源包和 APK 分开分发时，改这里的配置即可：
    // adb shell am start -n com.sdlpal.sdlpal/.MainActivity --es root <目录>  （记住，下次照用；传空串恢复默认）
    public static String resourceRoot(Context context) {
        String r = context.getSharedPreferences("pal98hd", 0).getString("root", "");
        return r.isEmpty() ? context.getExternalFilesDir(null).getPath() : r;
    }

    // 存档、配置：<私有外部目录>/save/
    private static void setAppPaths() {
        String root = resourceRoot(mAppContext);
        File save = new File(mAppContext.getExternalFilesDir(null), "save");
        save.mkdirs();
        File cfg = new File(save, "sdlpal.cfg"), def = new File(root, "game/sdlpal.cfg.default");
        if (!cfg.exists() && def.exists()) {
            try (InputStream in = new FileInputStream(def); OutputStream out = new FileOutputStream(cfg)) {
                byte[] buf = new byte[4096];
                int n;
                while ((n = in.read(buf)) > 0) out.write(buf, 0, n);
            } catch (IOException e) {
                Log.w(TAG, "copy sdlpal.cfg.default: " + e);
            }
        }
        SetAppPath(root + "/game", save.getPath(), cachePath);
        setHDArtPath(InstallActivity.installedArt(root));
    }

    public static boolean restoreAppPaths(Context context) {
        if (mAppContext == null) {
            mAppContext = context.getApplicationContext();
            cachePath = mAppContext.getCacheDir().getPath();
        }
        setAppPaths();
        return true;
    }

    public void StartGame() {
        new File(cachePath + "/running").delete();
        Intent intent = new Intent(this, PalActivity.class);   // 高清重制：不进原版设置页，直接开游戏
        intent.setFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP);
        startActivity(intent);
        finish();
    }

    @Override
    public void onDestroy() {
        super.onDestroy();
    }
}
